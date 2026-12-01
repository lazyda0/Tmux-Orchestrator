import argparse
import os
import shutil
import subprocess
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

import orchestrator
from tests.helpers import TemporaryDatabaseTestCase, database


def lifecycle_info(pane_id="%1", window_id="@1", target="test:1.0", command="cat"):
    return {
        "pane_id": pane_id,
        "window_id": window_id,
        "target": target,
        "window_target": target.rsplit(".", 1)[0],
        "window_name": "agent",
        "command": command,
        "dead": "1" if command == "dead" else "0",
        "activity": str(int(orchestrator.now().timestamp())),
        "pid": "123",
        "pane_count": "1",
    }


class LifecycleUnitTests(TemporaryDatabaseTestCase):
    def add_agent(self, agent_id, pane_id, **overrides):
        values = {
            "id": agent_id,
            "pane_id": pane_id,
            "window_id": "@" + pane_id[1:],
            "target": f"test:{pane_id[1:]}.0",
            "window_target": f"test:{pane_id[1:]}",
            "name": agent_id,
            "kind": "agent",
            "process_status": "running",
            "process_command": "cat",
            "lifecycle_state": "ready",
            "working_directory": self.temp_dir.name,
            "launch_command": "printf 'Claude Code ready\\n'; cat",
            "ready_pattern": orchestrator.DEFAULT_READY_PATTERN,
            "created_at": orchestrator.iso(orchestrator.now()),
            "updated_at": orchestrator.iso(orchestrator.now()),
        }
        values.update(overrides)
        with database() as conn:
            columns = ", ".join(values)
            placeholders = ", ".join("?" for _ in values)
            conn.execute(
                f"INSERT INTO agents ({columns}) VALUES ({placeholders})",
                tuple(values.values()),
            )
        return self.get_agent(agent_id)

    def get_agent(self, agent_id):
        with database() as conn:
            return conn.execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()

    def test_ready_requires_non_shell_process_and_marker(self):
        shell = lifecycle_info(command="zsh")
        running = lifecycle_info(command="cat")
        with mock.patch.object(
            orchestrator, "inspect_tmux_target", side_effect=[shell, running]
        ), mock.patch.object(
            orchestrator, "capture_agent_output", return_value="Claude Code ready"
        ), mock.patch.object(orchestrator.time, "sleep"):
            info, error = orchestrator.wait_for_agent_ready("%1", 1, "Claude Code")
        self.assertEqual("cat", info["command"])
        self.assertEqual("", error)

    def test_ready_timeout_does_not_accept_shell_prompt(self):
        with mock.patch.object(
            orchestrator, "inspect_tmux_target", return_value=lifecycle_info(command="zsh")
        ), mock.patch.object(
            orchestrator, "capture_agent_output", return_value="Claude Code"
        ), mock.patch.object(
            orchestrator.time, "monotonic", side_effect=[0, 0, 2]
        ), mock.patch.object(orchestrator.time, "sleep"):
            info, error = orchestrator.wait_for_agent_ready("%1", 1, "Claude Code")
        self.assertIsNone(info)
        self.assertIn("not ready", error)

    def test_stale_scrollback_marker_does_not_make_restart_ready(self):
        stale = "Claude Code ready"
        with mock.patch.object(
            orchestrator, "inspect_tmux_target", return_value=lifecycle_info()
        ), mock.patch.object(
            orchestrator, "capture_agent_output", return_value=stale
        ), mock.patch.object(
            orchestrator.time, "monotonic", side_effect=[0, 0, 2]
        ), mock.patch.object(orchestrator.time, "sleep"):
            info, error = orchestrator.wait_for_agent_ready(
                "%1", 1, "Claude Code", baseline_output=stale
            )
        self.assertIsNone(info)
        with mock.patch.object(
            orchestrator, "inspect_tmux_target", return_value=lifecycle_info()
        ), mock.patch.object(
            orchestrator, "capture_agent_output", return_value=stale + "\nClaude Code ready"
        ):
            info, error = orchestrator.wait_for_agent_ready(
                "%1", 1, "Claude Code", baseline_output=stale
            )
        self.assertIsNotNone(info)

    def test_restart_refuses_missing_window_and_respects_budget(self):
        missing = self.add_agent("agent-missing", "%1", restart_policy="on-failure")
        with mock.patch.object(orchestrator, "inspect_tmux_target", return_value=None), mock.patch.object(
            orchestrator, "tmux"
        ) as tmux:
            status, detail = orchestrator.restart_registered_agent(missing["id"])
        self.assertEqual("failed", status)
        self.assertIn("no replacement window", detail)
        self.assertFalse(any(call.args and call.args[0] == "new-window" for call in tmux.call_args_list))

        limited = self.add_agent(
            "agent-limited", "%2", process_status="shell", process_command="zsh",
            restart_attempts=1, max_restarts=1,
        )
        with mock.patch.object(
            orchestrator, "inspect_tmux_target", return_value=lifecycle_info(
                pane_id="%2", window_id="@2", target="test:2.0", command="zsh"
            )
        ), mock.patch.object(orchestrator, "capture_agent_output", return_value=""):
            status, detail = orchestrator.restart_registered_agent(limited["id"])
        self.assertEqual("failed", status)
        self.assertIn("restart limit", detail)

    def test_assignment_creation_and_schedule_revalidate_retirement_transactionally(self):
        assignee = self.add_agent("agent-assignee", "%1")
        creator = self.add_agent("agent-creator", "%2")
        scheduler = self.add_agent("agent-scheduler", "%3")
        with database() as conn:
            task_id = conn.execute(
                """INSERT INTO tasks (title, spec, acceptance_criteria, status, created_at, updated_at)
                   VALUES ('Work', 'Spec', 'Done', 'new', ?, ?)""",
                (orchestrator.iso(orchestrator.now()), orchestrator.iso(orchestrator.now())),
            ).lastrowid

        def inspect(target):
            number = target[1:] if target.startswith("%") else "1"
            return lifecycle_info(
                pane_id=f"%{number}", window_id=f"@{number}", target=f"test:{number}.0"
            )

        def retire_agent(agent_id):
            def retire_during_capture(_pane_id):
                with database() as conn:
                    conn.execute(
                        "UPDATE agents SET lifecycle_state = 'retired' WHERE id = ?", (agent_id,)
                    )
                return ""
            return retire_during_capture

        with mock.patch.object(orchestrator, "inspect_tmux_target", side_effect=inspect), mock.patch.object(
            orchestrator, "capture_agent_output", side_effect=retire_agent(assignee["id"])
        ):
            self.assertEqual(1, orchestrator.cmd_assign_task(argparse.Namespace(
                id=task_id, agent=assignee["id"], handoff="", send=False,
            )))
        with database() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        self.assertEqual("new", task["status"])
        self.assertIsNone(task["agent_id"])

        with mock.patch.object(orchestrator, "inspect_tmux_target", side_effect=inspect), mock.patch.object(
            orchestrator, "capture_agent_output", side_effect=retire_agent(creator["id"])
        ):
            self.assertEqual(1, orchestrator.cmd_create_task(argparse.Namespace(
                title="Late work", spec="Spec", accept="Done", project=None,
                agent=creator["id"], depends_on=[], send=False,
            )))
        with database() as conn:
            self.assertEqual(1, conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0])

        with mock.patch.object(orchestrator, "inspect_tmux_target", side_effect=inspect), mock.patch.object(
            orchestrator, "capture_agent_output", side_effect=retire_agent(scheduler["id"])
        ), mock.patch.object(orchestrator, "spawn_sleeper") as spawn:
            self.assertEqual(1, orchestrator.cmd_schedule(argparse.Namespace(
                minutes=5, note="late schedule", target=scheduler["id"]
            )))
        spawn.assert_not_called()
        with database() as conn:
            self.assertEqual(0, conn.execute("SELECT COUNT(*) FROM schedules").fetchone()[0])

    def test_retire_does_not_overwrite_task_completed_during_artifact_io(self):
        source = self.add_agent("agent-source", "%1")
        with database() as conn:
            task_id = conn.execute(
                """INSERT INTO tasks (title, spec, acceptance_criteria, agent_id, status,
                   created_at, updated_at) VALUES ('Work', 'Spec', 'Done', ?, 'in-progress', ?, ?)""",
                (source["id"], orchestrator.iso(orchestrator.now()), orchestrator.iso(orchestrator.now())),
            ).lastrowid
        original_write = orchestrator.write_verified_artifact

        def complete_during_handoff(directory, kind, extension, content):
            if kind == "handoff":
                with database() as conn:
                    conn.execute(
                        "UPDATE tasks SET status = 'done', completed_at = ?, updated_at = ? WHERE id = ?",
                        (orchestrator.iso(orchestrator.now()), orchestrator.iso(orchestrator.now()), task_id),
                    )
            return original_write(directory, kind, extension, content)

        with mock.patch.object(
            orchestrator, "inspect_tmux_target", return_value=lifecycle_info()
        ), mock.patch.object(orchestrator, "capture_agent_output", return_value=""), mock.patch.object(
            orchestrator, "tmux", return_value=subprocess.CompletedProcess([], 0, "transcript", "")
        ), mock.patch.object(
            orchestrator, "write_verified_artifact", side_effect=complete_during_handoff
        ):
            rc = orchestrator.cmd_retire_agent(argparse.Namespace(
                agent=source["id"], handoff="Point-in-time handoff", reassign_to=None,
                keep_window=False, force=False,
            ))
        self.assertEqual(0, rc)
        with database() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        self.assertEqual("done", task["status"])
        self.assertIsNotNone(task["completed_at"])

    def test_destination_retired_during_artifact_io_aborts_reassignment(self):
        source = self.add_agent("agent-source", "%1")
        destination = self.add_agent("agent-destination", "%2")
        with database() as conn:
            task_id = conn.execute(
                """INSERT INTO tasks (title, spec, acceptance_criteria, agent_id, status,
                   created_at, updated_at) VALUES ('Work', 'Spec', 'Done', ?, 'assigned', ?, ?)""",
                (source["id"], orchestrator.iso(orchestrator.now()), orchestrator.iso(orchestrator.now())),
            ).lastrowid
        original_write = orchestrator.write_verified_artifact

        def retire_destination(directory, kind, extension, content):
            if kind == "handoff":
                with database() as conn:
                    conn.execute(
                        "UPDATE agents SET lifecycle_state = 'retired' WHERE id = ?",
                        (destination["id"],),
                    )
            return original_write(directory, kind, extension, content)

        def inspect(target):
            return lifecycle_info(
                pane_id="%2" if target == "%2" else "%1",
                window_id="@2" if target == "%2" else "@1",
                target="test:2.0" if target == "%2" else "test:1.0",
            )

        with mock.patch.object(orchestrator, "inspect_tmux_target", side_effect=inspect), mock.patch.object(
            orchestrator, "capture_agent_output", return_value=""
        ), mock.patch.object(
            orchestrator, "tmux", return_value=subprocess.CompletedProcess([], 0, "transcript", "")
        ), mock.patch.object(
            orchestrator, "write_verified_artifact", side_effect=retire_destination
        ), mock.patch.object(orchestrator, "deliver_task_assignment") as deliver:
            rc = orchestrator.cmd_retire_agent(argparse.Namespace(
                agent=source["id"], handoff="Do not move to retired destination",
                reassign_to=destination["id"], keep_window=False, force=False,
            ))
        self.assertEqual(1, rc)
        with database() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        self.assertEqual(source["id"], task["agent_id"])
        self.assertEqual("assigned", task["status"])
        self.assertEqual("degraded", self.get_agent(source["id"])["lifecycle_state"])
        deliver.assert_not_called()

    def test_kill_failure_does_not_resolve_work_and_retry_finishes_retirement(self):
        source = self.add_agent("agent-source", "%1")
        with database() as conn:
            task_id = conn.execute(
                """INSERT INTO tasks (title, spec, acceptance_criteria, agent_id, status,
                   created_at, updated_at) VALUES ('Work', 'Spec', 'Done', ?, 'in-progress', ?, ?)""",
                (source["id"], orchestrator.iso(orchestrator.now()), orchestrator.iso(orchestrator.now())),
            ).lastrowid
        fail_kill = True

        def tmux_command(*args):
            if args[0] == "kill-pane" and fail_kill:
                return subprocess.CompletedProcess([], 1, "", "kill failed")
            return subprocess.CompletedProcess([], 0, "transcript", "")

        args = argparse.Namespace(
            agent=source["id"], handoff="Stopped only after close", reassign_to=None,
            keep_window=False, force=False,
        )
        with mock.patch.object(
            orchestrator, "inspect_tmux_target", return_value=lifecycle_info()
        ), mock.patch.object(orchestrator, "capture_agent_output", return_value=""), mock.patch.object(
            orchestrator, "tmux", side_effect=tmux_command
        ):
            self.assertEqual(1, orchestrator.cmd_retire_agent(args))
            with database() as conn:
                self.assertEqual("in-progress", conn.execute(
                    "SELECT status FROM tasks WHERE id = ?", (task_id,)
                ).fetchone()[0])
            self.assertEqual("ready", self.get_agent(source["id"])["lifecycle_state"])
            fail_kill = False
            self.assertEqual(0, orchestrator.cmd_retire_agent(args))
        with database() as conn:
            self.assertEqual("failed", conn.execute(
                "SELECT status FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()[0])
        self.assertEqual("retired", self.get_agent(source["id"])["lifecycle_state"])

    def test_retire_reassigns_tasks_and_schedule_after_saving_artifacts(self):
        source = self.add_agent("agent-source", "%1")
        destination = self.add_agent("agent-destination", "%2")
        with database() as conn:
            task_id = conn.execute(
                """INSERT INTO tasks (title, spec, acceptance_criteria, agent_id, status,
                   created_at, updated_at, assigned_at)
                   VALUES ('Work', 'Spec', 'Tests pass', ?, 'in-progress', ?, ?, ?)""",
                (
                    source["id"], orchestrator.iso(orchestrator.now()),
                    orchestrator.iso(orchestrator.now()), orchestrator.iso(orchestrator.now()),
                ),
            ).lastrowid
        schedule_id = self.insert_schedule(
            target=source["target"], agent_id=source["id"],
            due_at=orchestrator.iso(orchestrator.now() + orchestrator.timedelta(minutes=10)),
        )

        def inspect(target):
            return lifecycle_info(
                pane_id="%2" if target == "%2" else "%1",
                window_id="@2" if target == "%2" else "@1",
                target="test:2.0" if target == "%2" else "test:1.0",
            )

        with mock.patch.object(orchestrator, "inspect_tmux_target", side_effect=inspect), mock.patch.object(
            orchestrator, "capture_agent_output", return_value=""
        ), mock.patch.object(
            orchestrator, "tmux", return_value=subprocess.CompletedProcess([], 0, "full transcript", "")
        ), mock.patch.object(orchestrator, "deliver_task_assignment", return_value=True) as deliver:
            rc = orchestrator.cmd_retire_agent(argparse.Namespace(
                agent=source["id"], handoff="Continue from saved work",
                reassign_to=destination["id"], keep_window=False, force=False,
            ))
        self.assertEqual(0, rc)
        retired = self.get_agent(source["id"])
        self.assertEqual("retired", retired["lifecycle_state"])
        self.assertEqual("full transcript", Path(retired["transcript_path"]).read_text())
        self.assertIn("Continue from saved work", Path(retired["handoff_path"]).read_text())
        with database() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            schedule = conn.execute("SELECT * FROM schedules WHERE id = ?", (schedule_id,)).fetchone()
        self.assertEqual(destination["id"], task["agent_id"])
        self.assertEqual("assigned", task["status"])
        self.assertEqual(destination["id"], schedule["agent_id"])
        deliver.assert_called_once_with(task_id)

    def test_artifact_failure_aborts_retirement(self):
        source = self.add_agent("agent-source", "%1")
        with mock.patch.object(
            orchestrator, "inspect_tmux_target", return_value=lifecycle_info()
        ), mock.patch.object(orchestrator, "capture_agent_output", return_value=""), mock.patch.object(
            orchestrator, "tmux", return_value=subprocess.CompletedProcess([], 0, "transcript", "")
        ), mock.patch.object(
            orchestrator, "write_verified_artifact", side_effect=OSError("disk full")
        ):
            rc = orchestrator.cmd_retire_agent(argparse.Namespace(
                agent=source["id"], handoff="", reassign_to=None,
                keep_window=True, force=False,
            ))
        self.assertEqual(1, rc)
        self.assertEqual("ready", self.get_agent(source["id"])["lifecycle_state"])

    def test_missing_pane_requires_force_and_records_diagnostic_transcript(self):
        source = self.add_agent("agent-source", "%1")
        args = argparse.Namespace(
            agent=source["id"], handoff="", reassign_to=None,
            keep_window=True, force=False,
        )
        with mock.patch.object(orchestrator, "inspect_tmux_target", return_value=None):
            self.assertEqual(1, orchestrator.cmd_retire_agent(args))
            args.force = True
            self.assertEqual(0, orchestrator.cmd_retire_agent(args))
        retired = self.get_agent(source["id"])
        self.assertEqual("retired", retired["lifecycle_state"])
        self.assertIn("Transcript unavailable", Path(retired["transcript_path"]).read_text())

    def test_retire_without_destination_fails_work_and_cancels_schedule(self):
        source = self.add_agent("agent-source", "%1")
        with database() as conn:
            task_id = conn.execute(
                """INSERT INTO tasks (title, spec, acceptance_criteria, agent_id, status,
                   created_at, updated_at) VALUES ('Work', 'Spec', 'Done', ?, 'ack', ?, ?)""",
                (source["id"], orchestrator.iso(orchestrator.now()), orchestrator.iso(orchestrator.now())),
            ).lastrowid
        schedule_id = self.insert_schedule(
            target=source["target"], agent_id=source["id"], pid=123, worker_token="worker"
        )
        with mock.patch.object(
            orchestrator, "inspect_tmux_target", return_value=lifecycle_info()
        ), mock.patch.object(orchestrator, "capture_agent_output", return_value=""), mock.patch.object(
            orchestrator, "tmux", return_value=subprocess.CompletedProcess([], 0, "transcript", "")
        ), mock.patch.object(orchestrator, "stop_worker") as stop:
            rc = orchestrator.cmd_retire_agent(argparse.Namespace(
                agent=source["id"], handoff="Saved before retirement", reassign_to=None,
                keep_window=False, force=False,
            ))
        self.assertEqual(0, rc)
        stop.assert_called_once()
        with database() as conn:
            self.assertEqual("failed", conn.execute(
                "SELECT status FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()[0])
            self.assertEqual("cancelled", conn.execute(
                "SELECT status FROM schedules WHERE id = ?", (schedule_id,)
            ).fetchone()[0])


@unittest.skipUnless(shutil.which("tmux"), "tmux is required for lifecycle integration tests")
class LifecycleTmuxIntegrationTests(TemporaryDatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.socket = f"lifecycle-test-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        os.environ["TMUX_ORCHESTRATOR_TMUX_SOCKET"] = self.socket
        os.environ.pop("TMUX", None)
        os.environ.pop("TMUX_PANE", None)
        self.tmux("new-session", "-d", "-s", "test", "-n", "shell")

    def tearDown(self):
        conn = orchestrator.get_db()
        try:
            rows = conn.execute("SELECT id, pid, worker_token FROM schedules WHERE pid IS NOT NULL").fetchall()
            for row in rows:
                if orchestrator.worker_matches(row):
                    try:
                        os.kill(row["pid"], 15)
                    except ProcessLookupError:
                        pass
        finally:
            conn.close()
        subprocess.run(
            ["tmux", "-L", self.socket, "kill-server"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
        )
        orchestrator.reap_workers(wait=True)
        super().tearDown()

    def tmux(self, *args, check=True):
        return subprocess.run(
            ["tmux", "-L", self.socket, *args], capture_output=True,
            text=True, check=check, timeout=10,
        )

    def deploy(self, name="developer", restart="never", task=None, briefing=""):
        args = argparse.Namespace(
            session="test", name=name, cwd=self.temp_dir.name, role="developer",
            project="lifecycle", command="printf 'Claude Code ready\\n'; cat",
            briefing=briefing, task=task, handoff="", ready_timeout=3,
            ready_pattern=orchestrator.DEFAULT_READY_PATTERN, restart=restart, max_restarts=3,
        )
        rc = orchestrator.cmd_deploy_agent(args)
        conn = orchestrator.get_db()
        try:
            agent = conn.execute("SELECT * FROM agents WHERE name = ?", (name,)).fetchone()
        finally:
            conn.close()
        return rc, agent

    def wait_for_shell(self, pane_id):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            command = self.tmux(
                "display-message", "-p", "-t", pane_id, "#{pane_current_command}"
            ).stdout.strip()
            if command in orchestrator.SHELL_COMMANDS:
                return
            time.sleep(0.05)
        self.fail(f"agent process did not exit: {command}")

    def test_retirement_during_deploy_is_not_overwritten(self):
        def retire_during_ready_wait(pane_id, timeout, pattern, baseline, command):
            with database() as conn:
                conn.execute(
                    """UPDATE agents SET lifecycle_state = 'retired', restart_policy = 'never',
                       restart_token = NULL WHERE name = 'developer'"""
                )
            info = orchestrator.inspect_tmux_target(pane_id)
            info["command"] = "cat"
            return info, ""

        with mock.patch.object(
            orchestrator, "wait_for_agent_ready", side_effect=retire_during_ready_wait
        ):
            rc, agent = self.deploy()
        self.assertEqual(1, rc)
        self.assertEqual("retired", agent["lifecycle_state"])

    def test_deploy_registers_ready_agent_and_retire_saves_verified_artifacts(self):
        rc, agent = self.deploy(briefing="briefing text")
        self.assertEqual(0, rc)
        self.assertEqual("ready", agent["lifecycle_state"])
        self.assertEqual(str(Path(self.temp_dir.name).resolve()), agent["working_directory"])
        self.assertEqual(2, len(self.tmux("list-windows", "-t", "test").stdout.splitlines()))
        duplicate_rc, _ = self.deploy()
        self.assertEqual(1, duplicate_rc)
        self.assertEqual(2, len(self.tmux("list-windows", "-t", "test").stdout.splitlines()))

        rc = orchestrator.cmd_retire_agent(argparse.Namespace(
            agent=agent["id"], handoff="No active tasks", reassign_to=None,
            keep_window=False, force=False,
        ))
        self.assertEqual(0, rc)
        with database() as conn:
            retired = conn.execute("SELECT * FROM agents WHERE id = ?", (agent["id"],)).fetchone()
        self.assertEqual("retired", retired["lifecycle_state"])
        self.assertIn("Claude Code ready", Path(retired["transcript_path"]).read_text())
        self.assertIn("No active tasks", Path(retired["handoff_path"]).read_text())
        self.assertEqual(1, len(self.tmux("list-windows", "-t", "test").stdout.splitlines()))

    def test_deploy_task_and_retire_reassigns_to_ready_agent(self):
        self.assertEqual(0, orchestrator.cmd_create_task(argparse.Namespace(
            title="Lifecycle task", spec="Deploy and hand off", accept="Task remains linked",
            project="lifecycle", agent=None, depends_on=[], send=False,
        )))
        rc, source = self.deploy(name="source", task="task-1")
        self.assertEqual(0, rc)
        rc, destination = self.deploy(name="destination")
        self.assertEqual(0, rc)
        schedule_id = self.insert_schedule(
            target=source["target"], agent_id=source["id"],
            due_at=orchestrator.iso(orchestrator.now() + orchestrator.timedelta(minutes=10)),
        )
        rc = orchestrator.cmd_retire_agent(argparse.Namespace(
            agent=source["id"], handoff="Resume lifecycle task",
            reassign_to=destination["id"], keep_window=False, force=False,
        ))
        self.assertEqual(0, rc)
        with database() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id = 1").fetchone()
            schedule = conn.execute("SELECT * FROM schedules WHERE id = ?", (schedule_id,)).fetchone()
        self.assertEqual(destination["id"], task["agent_id"])
        self.assertEqual("assigned", task["status"])
        self.assertIn("Resume lifecycle task", task["handoff_summary"])
        self.assertEqual(destination["id"], schedule["agent_id"])

    def test_recovery_restarts_in_same_pane_without_duplicate(self):
        rc, agent = self.deploy(restart="on-failure")
        self.assertEqual(0, rc)
        original_pane = agent["pane_id"]
        self.tmux("send-keys", "-t", original_pane, "C-c")
        self.wait_for_shell(original_pane)
        self.assertEqual(0, orchestrator.cmd_recover(None))
        with database() as conn:
            restarted = conn.execute("SELECT * FROM agents WHERE id = ?", (agent["id"],)).fetchone()
        self.assertEqual("ready", restarted["lifecycle_state"])
        self.assertEqual(original_pane, restarted["pane_id"])
        self.assertEqual(1, restarted["restart_attempts"])
        self.assertEqual(2, len(self.tmux("list-windows", "-t", "test").stdout.splitlines()))
        self.assertEqual(0, orchestrator.cmd_recover(None))
        with database() as conn:
            self.assertEqual(1, conn.execute(
                "SELECT restart_attempts FROM agents WHERE id = ?", (agent["id"],)
            ).fetchone()[0])
    def test_stale_restart_claim_is_completed_without_new_attempt(self):
        rc, agent = self.deploy(restart="on-failure")
        self.assertEqual(0, rc)
        with database() as conn:
            conn.execute(
                """UPDATE agents SET lifecycle_state = 'restarting', restart_token = 'stale-token',
                   restart_claimed_at = ?, restart_attempts = 1 WHERE id = ?""",
                (
                    orchestrator.iso(orchestrator.now() - orchestrator.timedelta(
                        seconds=orchestrator.AGENT_RESTART_LEASE_SECONDS + 1
                    )),
                    agent["id"],
                ),
            )
        self.assertEqual(0, orchestrator.cmd_recover(None))
        with database() as conn:
            recovered = conn.execute("SELECT * FROM agents WHERE id = ?", (agent["id"],)).fetchone()
        self.assertEqual("ready", recovered["lifecycle_state"])
        self.assertIsNone(recovered["restart_token"])
        self.assertEqual(1, recovered["restart_attempts"])

    def test_concurrent_restart_has_one_claimant(self):
        rc, agent = self.deploy(restart="on-failure")
        self.assertEqual(0, rc)
        pane_id = agent["pane_id"]
        self.tmux("send-keys", "-t", pane_id, "C-c")
        self.wait_for_shell(pane_id)
        results = []
        threads = [
            threading.Thread(
                target=lambda: results.append(orchestrator.restart_registered_agent(agent["id"]))
            ) for _ in range(2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(2, len(results))
        self.assertTrue(all(status in ("active", "restarted") for status, _ in results), results)
        with database() as conn:
            restarted = conn.execute("SELECT * FROM agents WHERE id = ?", (agent["id"],)).fetchone()
        self.assertEqual(1, restarted["restart_attempts"])
        self.assertEqual("ready", restarted["lifecycle_state"])
        self.assertEqual(pane_id, restarted["pane_id"])
        self.assertEqual(2, len(self.tmux("list-windows", "-t", "test").stdout.splitlines()))


if __name__ == "__main__":
    unittest.main()
