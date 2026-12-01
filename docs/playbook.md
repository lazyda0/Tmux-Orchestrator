# Playbook - Detailed Orchestrator Recipes

Load a section when the task requires it (see the index in CLAUDE.md). Do not read this file top to bottom - it is a reference, not a protocol.

---

## Startup Behavior - Tmux Window Naming

*Когда читать / When to read: the user asks to organize or rename tmux windows, or at orchestrator first start.*

### Auto-Rename Feature
When Claude starts in the orchestrator, it should:
1. **Ask the user**: "Would you like me to rename all tmux windows with descriptive names for better organization?"
2. **If yes**: Analyze each window's content and rename them with meaningful names
3. **If no**: Continue with existing names

### Window Naming Convention
Windows should be named based on their actual function:
- **Claude Agents**: `Claude-Frontend`, `Claude-Backend`, `Claude-Convex`
- **Dev Servers**: `NextJS-Dev`, `Frontend-Dev`, `Uvicorn-API`
- **Shells/Utilities**: `Backend-Shell`, `Frontend-Shell`
- **Services**: `Convex-Server`, `Orchestrator`
- **Project Specific**: `Notion-Agent`, etc.

### How to Rename Windows
```bash
# Rename a specific window
tmux rename-window -t session:window-index "New-Name"

# Example:
tmux rename-window -t ai-chat:0 "Claude-Convex"
tmux rename-window -t glacier-backend:3 "Uvicorn-API"
```

### Benefits
- **Quick Navigation**: Easy to identify windows at a glance
- **Better Organization**: Know exactly what's running where
- **Reduced Confusion**: No more generic "node" or "zsh" names
- **Project Context**: Names reflect actual purpose

---

## Project Startup Sequence

*When to read: user says "Open/Start/Fire up [Project Name]".*

Follow this systematic sequence to start any project:

### 1. Find the Project
```bash
# List all directories in ~/Projects to find projects
ls -la ~/Projects/ | grep "^d" | awk '{print $NF}' | grep -v "^\."

# If project name is ambiguous, list matches
ls -la ~/Projects/ | grep -i "task"  # for "task templates"
```

### 2. Create Tmux Session
```bash
# Create session with project name (use hyphens for spaces)
PROJECT_NAME="task-templates"  # or whatever the folder is called
PROJECT_PATH="$HOME/Projects/$PROJECT_NAME"
tmux new-session -d -s $PROJECT_NAME -c "$PROJECT_PATH"
```

### 3. Set Up Standard Windows
```bash
# Window 0: Shell
tmux rename-window -t $PROJECT_NAME:0 "Shell"

# Dev Server (will start app here)
tmux new-window -t $PROJECT_NAME -n "Dev-Server" -c "$PROJECT_PATH"
```

### 4. Deploy and Brief the Claude Agent
Use the managed lifecycle so startup is verified rather than relying on a fixed sleep. This creates a new `Claude-Agent` window in the existing session, launches the default `claude` command, registers stable IDs, waits for readiness, and only then delivers the briefing:
```bash
python3 orchestrator.py deploy-agent "$PROJECT_NAME" \
  --name "Claude-Agent" --cwd "$PROJECT_PATH" \
  --role project-manager --project "$PROJECT_NAME" \
  --briefing "You are responsible for the $PROJECT_NAME codebase. Your duties include:
1. Getting the application running
2. Checking GitHub issues for priorities
3. Working on highest priority tasks
4. Keeping the orchestrator informed of progress

First, analyze the project to understand:
- What type of project this is (check package.json, requirements.txt, etc.)
- How to start the development server
- What the main purpose of the application is

Then start the dev server in the Dev-Server window and begin working on priority issues."
```
Save the printed `agent-...` ID for future messages and schedules. For readiness markers, custom commands, and failure handling, see **Agent Lifecycle Management**.

### 5. Project Type Detection (Agent Should Do This)
The agent should check for:
```bash
# Node.js project
test -f package.json && cat package.json | grep scripts

# Python project
test -f requirements.txt || test -f pyproject.toml || test -f setup.py

# Ruby project
test -f Gemfile

# Go project
test -f go.mod
```

### 6. Start Development Server (Agent Should Do This)
Based on project type, the agent should start the appropriate server in window 2:
```bash
# For Next.js/Node projects
tmux send-keys -t $PROJECT_NAME:Dev-Server "npm install && npm run dev" Enter

# For Python/FastAPI
tmux send-keys -t $PROJECT_NAME:Dev-Server "source venv/bin/activate && uvicorn app.main:app --reload" Enter

# For Django
tmux send-keys -t $PROJECT_NAME:Dev-Server "source venv/bin/activate && python manage.py runserver" Enter
```

### 7. Check GitHub Issues (Agent Should Do This)
```bash
# Check if it's a git repo with remote
git remote -v

# Use GitHub CLI to check issues
gh issue list --limit 10

# Or check for TODO.md, ROADMAP.md files
ls -la | grep -E "(TODO|ROADMAP|TASKS)"
```

### 8. Monitor and Report Back
The orchestrator should:
```bash
# Check agent status periodically
tmux capture-pane -t $PROJECT_NAME:Claude-Agent -p | tail -30

# Check if dev server started successfully
tmux capture-pane -t $PROJECT_NAME:Dev-Server -p | tail -20

# Monitor for errors
tmux capture-pane -t $PROJECT_NAME:Dev-Server -p | grep -i error
```

### Example: Starting "Task Templates" Project
```bash
# 1. Find project
ls -la ~/Projects/ | grep -i task
# Found: task-templates

# 2. Create session
tmux new-session -d -s task-templates -c "$HOME/Projects/task-templates"

# 3. Set up shell and dev-server windows
tmux rename-window -t task-templates:0 "Shell"
tmux new-window -t task-templates -n "Dev-Server" -c "$HOME/Projects/task-templates"

# 4. Deploy Claude and deliver the briefing after readiness
python3 orchestrator.py deploy-agent task-templates \
  --name "Claude-Agent" --cwd "$HOME/Projects/task-templates" \
  --role project-manager --project task-templates \
  --briefing "You are the Project Manager for task-templates. Analyze the project, check priorities, start the dev server in Dev-Server, and report your plan."
```

### Important Notes
- Always verify project exists before creating session
- Use project folder name for session name (with hyphens for spaces)
- Let the agent figure out project-specific details
- Monitor for successful startup before considering task complete

---

## Creating a Project Manager

*When to read: user says "Create a project manager for [session]".*

### 1. Analyze the Session
```bash
# List windows in the session
tmux list-windows -t [session] -F "#{window_index}: #{window_name}"

# Check each window to understand project
tmux capture-pane -t [session]:0 -p | tail -50
```

### 2. Get the Project Path
```bash
# Get project path from an existing window
PROJECT_PATH=$(tmux display-message -t [session]:0 -p '#{pane_current_path}')
```

### 3. Deploy and Brief the PM
`deploy-agent` creates the `Project-Manager` window, starts `claude`, registers its stable identity, waits for the ready marker, and then sends this briefing:
```bash
python3 orchestrator.py deploy-agent [session] \
  --name "Project-Manager" --cwd "$PROJECT_PATH" \
  --role project-manager --briefing "You are the Project Manager for this project. Your responsibilities:

1. **Quality Standards**: Maintain exceptionally high standards. No shortcuts, no compromises.
2. **Verification**: Test everything. Trust but verify all work.
3. **Team Coordination**: Manage communication between team members efficiently.
4. **Progress Tracking**: Monitor velocity, identify blockers, report to orchestrator.
5. **Risk Management**: Identify potential issues before they become problems.

Key Principles:
- Be meticulous about testing and verification
- Create test plans for every feature
- Ensure code follows best practices
- Track technical debt
- Communicate clearly and constructively

First, analyze the project and existing team members, then introduce yourself to the developer in window 0."
```
Save the printed agent ID. If readiness or briefing delivery fails, inspect the error and `list-agents`; do not create a second PM window.

### 4. PM Introduction Protocol
The PM should:
```bash
# Check developer window
tmux capture-pane -t [session]:0 -p | tail -30

# Introduce themselves
./send-claude-message.sh [session]:0 "Hello! I'm the new Project Manager for this project. I'll be helping coordinate our work and ensure we maintain high quality standards. Could you give me a brief status update on what you're currently working on?"
```

---

## Communication Protocols

*When to read: setting up multi-agent coordination, writing status requests, running standups.*

### Hub-and-Spoke Model
To prevent communication overload (n² complexity), use structured patterns:
- Developers report to PM only
- PM aggregates and reports to Orchestrator
- Cross-functional communication goes through PM
- Emergency escalation directly to Orchestrator

### Daily Standup (Async)
```bash
# PM asks each team member
./send-claude-message.sh [session]:[dev-window] "STATUS UPDATE: Please provide: 1) Completed tasks, 2) Current work, 3) Any blockers"
# Wait for response, then aggregate
```

### Message Templates

#### Status Update
```
STATUS [AGENT_NAME] [TIMESTAMP]
Completed:
- [Specific task 1]
- [Specific task 2]
Current: [What working on now]
Blocked: [Any blockers]
ETA: [Expected completion]
```

#### Task Assignment
```
TASK [ID]: [Clear title]
Assigned to: [AGENT]
Objective: [Specific goal]
Success Criteria:
- [Measurable outcome]
- [Quality requirement]
Priority: HIGH/MED/LOW
```

---

## Agent and Task Registry

*When to read: registering agents, using stable agent selectors, assigning persistent work, processing ACKs, or handing off tasks.*

### Register and synchronize agents

```bash
python3 orchestrator.py register-agent frontend:0 \
  --name frontend-dev --role developer --project web --kind agent
python3 orchestrator.py list-agents
python3 orchestrator.py sync-agents                 # refresh every registered agent
python3 orchestrator.py sync-agents agent-0123456789ab
```

`register-agent` requires an existing tmux target and prints a generated `agent-...` ID. `--kind` is one of `agent`, `shell`, `dev-server`, or `service`. Registration stores the stable tmux `pane_id` (for example `%7`) and `window_id` (for example `@3`) alongside the current textual pane/window targets. It establishes an output baseline for liveness; each assignment separately records the existing count of that task's ACK lines.

On sync, delivery, or registered-agent scheduling, the orchestrator resolves the stable pane first. If that pane no longer exists, it tries the stable window, but adopts its current pane only when the window has exactly one pane and that pane is not registered to a different agent. This handles unambiguous pane recreation without guessing in a multi-pane window. It then refreshes the textual target after renames. If neither stable ID exists or fallback is ambiguous, it marks the agent `missing` and rejects the operation. **There is no fallback to a matching session name, window name, or registered `name`.** This prevents a replacement window with a familiar name from receiving another agent's work.

`list-agents` reports stored state; it does not capture panes itself. Run `sync-agents` before interpreting current output or ACK activity. `health` also synchronizes registered agents.

### Agent and task selectors

Prefer `agent_id` everywhere a registered agent is accepted. Agent selectors may be:

- the generated agent ID, such as `agent-0123456789ab`;
- a stable tmux pane ID (`%7`) or window ID (`@3`);
- the agent's current textual pane target (`session:2.0`) or window target (`session:2`), if it identifies exactly one registered agent.

Ambiguous stored targets are rejected with a request for `agent_id` or `pane_id`. These selectors work with `sync-agents [agent]`, `create-task --agent`, `assign-task ... <agent>`, and `list-tasks --agent`. The messaging and scheduling shims also resolve them, as do `orchestrator.py send`, `heartbeat`, and `cancel --target`:

```bash
./send-claude-message.sh agent-0123456789ab "Please review task-4."
./schedule_with_note.sh 30 "Review task-4" agent-0123456789ab
```

Unregistered textual tmux targets continue to work for ordinary messaging and scheduling. Once a selector identifies a registered agent, however, a missing stable target is an error rather than an invitation to send to raw text or a similar name. Task IDs accept either `4` or `task-4` in `assign-task`, `set-task-status`, `show-task`, and `--depends-on`.

### Create tasks and dependencies

Create an unassigned task (`new`), or assign it immediately (`assigned`):

```bash
python3 orchestrator.py create-task "Design login flow" \
  --spec "Use the existing session API and document the UI states." \
  --accept "Empty, loading, success, and error states are specified." \
  --project web

# Assign the saved new task.
python3 orchestrator.py assign-task task-1 agent-0123456789ab --send

# After task-1 reaches done, create and assign dependent work.
python3 orchestrator.py create-task "Implement login form" \
  --spec "Implement the approved flow without changing the session API." \
  --accept "Valid users log in; invalid credentials show an error; tests pass." \
  --project web --agent agent-0123456789ab \
  --depends-on task-1 --send
```

`title`, `--spec`, and `--accept` must be non-empty. Repeat `--depends-on` for multiple prerequisites; duplicates and nonexistent dependencies are rejected. A dependency blocks initial assignment and reassignment until its status is `done`. `list-tasks` shows incomplete prerequisites as `blocked-by=...`. Dependencies do not automatically assign or dispatch work when they complete. `--send` requires `--agent`; without it, the assignment is saved but no task message is sent.

### Delivery, exact ACKs, and liveness evidence

`--send` delivers the task title, spec, acceptance criteria, any stored handoff summary, and an instruction to reply with the exact ACK. Task fields are normalized to one line in the generated assignment so a multiline spec cannot itself produce a standalone ACK. The assignment is committed before delivery. A failed delivery returns a nonzero command status but leaves the task assigned for diagnosis. Delivery creates both a task-linked message audit row and a `delivery` event. As with all messaging, `verified` means the unique input marker was observed in the pane—not that Claude read, accepted, or completed the task.

After accepting, the assigned agent must output exactly:

```text
ACK task-2
```

The line may have surrounding whitespace, but no quotes, prefix, suffix, or other prose. `ACK`, `ACK task`, `ACK: task-2`, and `please output ACK task-2` do not count. Run `python3 orchestrator.py sync-agents <agent_id>` to capture it. The orchestrator requires all of the following:

1. The line occurs more times than it did in the assignment's ACK baseline, so old scrollback is not reused.
2. It appears in the currently assigned agent's pane.
3. The task is still `assigned`.

A valid observation changes only that task to `ack`, sets its `ack_at`, adds an `ack` event, and updates the agent's `last_ack_at`. Repeating sync does not apply the same ACK again.

The three agent timestamps answer different questions:

- **`last_outbound_at`**: a verified message to the agent, or a manually recorded heartbeat, occurred. This is outbound delivery activity only.
- **`last_observed_output_at`**: sync captured content different from the stored baseline/hash. Before hashing, the orchestrator removes its known delivery payloads (message body plus attempt marker) using the message audit and collapses whitespace. Its own echoed input therefore does not count, even after failed verification, while other agent content in the same capture does count. This is evidence of new pane content, not proof of task quality.
- **`last_ack_at`**: sync accepted a new standalone ACK for one of that agent's assigned tasks.

For registered `kind=agent` entries, health staleness uses observed output and ACK evidence, not `last_outbound_at`. Quiet shells, dev servers, and services are not subjected to that agent-output staleness rule.

### Advance, review, fail, and hand off tasks

The normal lifecycle is:

```text
new -> assigned -> ack -> in-progress -> review -> done
```

`new` becomes `assigned` through creation with `--agent` or `assign-task`; it cannot skip directly to `in-progress`. `assigned` advances to `ack` only through observation of a valid ACK, not `set-task-status`. The exact manual transitions are:

| Current | Allowed next statuses |
|---|---|
| `ack` | `in-progress`, `failed` |
| `in-progress` | `review`, `failed` |
| `review` | `in-progress`, `done`, `failed` |
| `new`, `assigned`, `done`, `failed` | none via `set-task-status` |

A `failed` task can be assigned again, which resets it to `assigned` and clears its previous ACK/completion timestamps. A `done` task cannot be reassigned. Status updates can preserve implementation metadata and append an event note:

```bash
python3 orchestrator.py set-task-status task-2 in-progress \
  --branch feature/login --worktree /path/to/worktree --note "Starting implementation"
python3 orchestrator.py set-task-status task-2 review --note "Ready for QA"
python3 orchestrator.py set-task-status task-2 done --result "Tests pass; login flow verified"
```

Changing an assigned task to a **different** agent requires a non-empty handoff summary, including when the previous attempt failed:

```bash
python3 orchestrator.py assign-task task-2 agent-fedcba098765 \
  --handoff "UI is complete; validation tests remain on feature/login." --send
```

The handoff is stored on the task, included in its `reassigned` event, and added to the generated assignment message. Assignment resets the ACK baseline for the destination agent.

### Inspect tasks, deliveries, and events

```bash
python3 orchestrator.py list-tasks                         # active: excludes done/failed
python3 orchestrator.py list-tasks --all                   # include terminal tasks
python3 orchestrator.py list-tasks --agent agent-0123456789ab --project web
python3 orchestrator.py show-task task-2
```

`list-tasks` combines filters and identifies incomplete dependencies. `show-task` displays the full spec and acceptance criteria, assignment and ACK timestamps, branch/worktree, handoff and result summaries, all dependencies, task-linked assignment deliveries (including status/error), and chronological `created`, `assigned`, `reassigned`, `ack`, `status`, and `delivery` events. Use the delivery ID and event history to distinguish input delivery, acceptance, implementation, review, and completion instead of treating any single signal as proof of all of them.

---

## Team Deployment

*When to read: user says "Work on [new project]" and team size is unclear.*

### 1. Project Analysis
```bash
# Find project
ls -la ~/Projects/ | grep -i "[project-name]"

# Analyze project type
cd ~/Projects/[project-name]
test -f package.json && echo "Node.js project"
test -f requirements.txt && echo "Python project"
```

### 2. Propose Team Structure

**Small Project**: 1 Developer + 1 PM
**Medium Project**: 2 Developers + 1 PM + 1 QA
**Large Project**: Lead + 2 Devs + PM + QA + DevOps

### 3. Deploy Team
Create the session first, then deploy each agent into that existing session with a unique name, explicit cwd, role-specific briefing, and the desired restart policy:
```bash
python3 orchestrator.py deploy-agent [session] --name Project-Manager \
  --cwd "$PROJECT_PATH" --role project-manager --project [project] \
  --briefing "Coordinate the team, enforce quality, and report blockers."
python3 orchestrator.py deploy-agent [session] --name Developer-1 \
  --cwd "$PROJECT_PATH" --role developer --project [project] \
  --briefing "Implement assigned tasks and keep the PM informed." \
  --restart on-failure --max-restarts 3
```
Repeat with distinct names for QA, DevOps, or additional developers. Use the printed stable agent IDs for assignments and check-ins; do not manually pre-create the same windows.

---

## Agent Lifecycle Management

*When to read: deploying a managed agent, restarting a stopped process, retiring an agent, or before killing any registered agent window.*

Use `deploy-agent` / `restart-agent` / `retire-agent` for managed lifecycles. `register-agent` remains useful for an already-running external agent, but registration alone does not record launch metadata and therefore does not make that agent restartable.

### Deploy and verify readiness

The session is the name of an **existing** tmux session. Deployment creates a detached window, registers its stable IDs, launches the process, and waits for readiness before sending optional work:

```bash
python3 orchestrator.py deploy-agent frontend \
  --name frontend-dev --cwd "$HOME/Projects/web" \
  --role developer --project web \
  --briefing "Own frontend development; inspect the project and propose a plan." \
  --restart on-failure --max-restarts 3
```

Save the printed `agent-...` ID and use it for subsequent messaging, scheduling, task, restart, and retirement operations. Deployment validates all of the following **before creating a window**:

- `--name` is non-empty, no window with that exact name exists in the target session, and no non-retired registered agent anywhere in the registry has that name. A retired agent's name may be reused.
- `--cwd` resolves to an existing directory. It is stored as the agent's working directory and used for later restarts.
- `--ready-pattern` is a valid Python regular expression; `--ready-timeout` and `--max-restarts` are positive integers.
- The launch command is non-empty and single-line. Newlines and carriage returns are rejected.

The default command is `claude`. For another agent, provide one shell command line and a marker that its interface prints only when it can accept work:

```bash
python3 orchestrator.py deploy-agent tools --name reviewer --cwd /existing/project \
  --command 'my-agent --interactive' \
  --ready-timeout 90 --ready-pattern '(?i)reviewer ready'
```

Readiness requires **both** a live non-shell pane process (`zsh`, `bash`, `sh`, and `fish` do not qualify) and a regex match in captured pane output. A shell prompt containing "Claude" is not enough. The default, case-insensitive pattern is:

```text
(?i)(claude\s+code|welcome\s+to\s+claude|\?\s*for\s+shortcuts|accept\s+edits)
```

`--ready-timeout` is in seconds and defaults to 60. On deployment and ordinary restart, the orchestrator removes the echoed launch command from consideration and requires more regex matches than existed in the pre-launch baseline, so an old marker in scrollback is not reused. A timeout, early process exit, or dead pane makes deployment fail and marks an already-registered agent `degraded` with `last_error`; a failure transcript is saved when possible. If failure occurs before registration, the newly created pane is cleaned up. Lifecycle-token guards prevent a concurrent retirement from being overwritten by a late deployment result.

After readiness, `--briefing` is delivered through the normal verified-message path. `--task task-N` assigns an existing task with delivery enabled, and `--handoff` is passed to that assignment; the usual dependency and different-agent handoff rules apply. A briefing or assignment error returns nonzero even though the agent remains registered and `ready`. Do not respond by creating a duplicate window—inspect `list-agents`, the task, and the delivery error first.

### Schema v3 lifecycle metadata

Opening the database runs the additive migration to schema version 3. In addition to stable identity and liveness fields, each agent row now has:

| Field group | Metadata |
|---|---|
| Launch | `working_directory`, `launch_command`, `ready_pattern`, `ready_timeout_seconds` |
| Lifecycle | `lifecycle_state`, `ready_at`, `started_at`, `stopped_at`, `last_error` |
| Restart | `restart_policy`, `restart_attempts`, `max_restarts`, `restart_token`, `restart_claimed_at` |
| Artifacts | `transcript_path`, `handoff_path` |

Lifecycle states are `external` (ordinary `register-agent`), `deploying`, `ready`, `degraded`, `restarting`, and `retired`. Process state is tracked separately and can be `running`, `shell`, `dead`, `missing`, or `stopped`. `list-agents` shows the stored lifecycle, cwd, restart budget, ready timestamp, artifact paths, and last error; run `sync-agents` when current process/output evidence is needed. The restart token and claim timestamp are internal lease fields used to prevent duplicate concurrent restarts.

### Restart manually or during recovery

```bash
python3 orchestrator.py restart-agent agent-0123456789ab
python3 orchestrator.py restart-agent agent-0123456789ab --ready-timeout 90
python3 orchestrator.py restart-agent agent-0123456789ab --reset
```

Manual restart works for either restart policy, but not for `external` agents without launch metadata or for retired agents. It has these semantics:

- If the registered process is already running, the command reports `active`, succeeds, and does not launch a duplicate.
- A stopped shell is reused; a dead pane is respawned with the stored cwd. The stored command and ready pattern are reused, while `--ready-timeout` overrides only the wait duration for this attempt.
- Stable `pane_id`/`window_id` addressing is authoritative. Normal sync may adopt the sole unowned pane in the stable window, but a missing or ambiguous stable target fails with **no replacement window created** and no session/window/name guess.
- Each actual restart claim increments `restart_attempts`, including an attempt that later fails. At `max_restarts` (default 3), further attempts require `--reset`. Resetting the counter does not itself force a restart if the agent is already running.
- Once ready after an actual restart, the agent receives a recovery briefing listing its active tasks and directing it to inspect their saved specs rather than repeat completed work. A delivery failure returns nonzero after the process has restarted. Completing an expired claim for an already-running process does not resend this briefing.
- Ordinary restart readiness establishes a pre-launch marker baseline and ignores the echoed launch command, just like initial deployment. Recovery can also complete an expired restart lease for an already-running process without consuming another restart attempt or launching a duplicate.

`python3 orchestrator.py recover` performs schedule recovery **and** scans agents with `restart_policy='on-failure'` in `ready`, `degraded`, or `restarting` state. Already running agents and recent restart leases count as active; stopped eligible agents are restarted within their remaining budgets. Exhausted budgets and failed restarts make recovery return nonzero. Agents using the default `--restart never`, retired agents, and external agents are not automatically restarted. There is no separate always-running watcher: recovery runs at orchestrator startup, through installed recovery hooks, or when explicitly invoked. A sleeping or powered-off host cannot restart anything until recovery next runs.

### Retire with durable artifacts and explicit work disposition

```bash
# Reassign active work to a different running, non-retired agent.
python3 orchestrator.py retire-agent agent-0123456789ab \
  --handoff "Login UI is committed on feature/login; validation and QA remain." \
  --reassign-to agent-fedcba098765

# Without a destination, fail active work and cancel its future delivery.
python3 orchestrator.py retire-agent agent-0123456789ab \
  --handoff "Stopped before validation; see the transcript and task specs."
```

Retirement first syncs the source and captures its complete transcript. A missing/unavailable source aborts retirement unless `--force` is supplied. The destination, if any, must be different, non-retired, and currently running a non-shell process; this check does not rerun its ready regex. A non-empty `--handoff` is mandatory if the source has tasks in `assigned`, `ack`, `in-progress`, or `review` state, with or without reassignment. `--force` bypasses only the live-source requirement, not artifact writing, handoff validation, or destination validation.

Artifacts are stored under `<database-parent>/agent_logs/<agent_id>/`, normally `registry/agent_logs/<agent_id>/`. Filenames include a UTC timestamp, random token, and `transcript.log` or `handoff.md` kind. Each file is written to a temporary file, flushed and fsynced, atomically renamed, then read back and SHA-256-checked. **Verified artifact** therefore means the local file passed its integrity check, not that an agent acknowledged the handoff. Retirement refuses to proceed if artifact creation fails.

The Markdown handoff records agent identity, role/project, target, cwd, the supplied summary, and snapshots of active task specs, acceptance criteria, branch/worktree, and prior handoffs. With `--force`, the transcript artifact and handoff explicitly record why live transcript content was unavailable. The final paths are saved on the agent row and printed by `retire-agent`/`list-agents`.

After artifacts are durable, the source is synced again, the destination is rechecked, and the live source pane is closed **before** work is resolved. A close failure aborts before task/schedule changes, leaves the source non-retired, and can be retried. The final transaction rereads the source, destination, and current active tasks: tasks completed or moved during artifact I/O are not overwritten, newly active work is included, and a retired/stopped destination aborts reassignment. Task creation, assignment, and registered scheduling also revalidate the destination's lifecycle inside their write transactions, so work cannot be committed to an agent after retirement. If a late abort occurs after the source was closed, the source becomes `degraded`/`stopped` with its work still owned by the source; retry retirement after choosing a valid destination. Work is then resolved as follows:

| Item | With `--reassign-to` | Without a destination |
|---|---|---|
| Active tasks (`assigned`, `ack`, `in-progress`, `review`) | Move to the destination, return to `assigned`, clear old ACK state, store the handoff, add a `reassigned` event, and deliver fresh assignments | Become `failed`, retain the handoff summary, and add status events |
| Source `pending` schedules | Move their `agent_id` and current target to the destination | Cancel and stop their pending workers |
| Source `firing` schedules | Cancel; in-flight delivery is not reassigned | Cancel |
| Destination's existing `pending` schedules | Cancel to avoid duplicate pending schedules at the destination | Not applicable |
| Done/failed tasks and terminal schedule history | Unchanged | Unchanged |

Assignment delivery happens after retirement is committed. If it fails, the reassignment and artifacts remain saved and the command returns nonzero for diagnosis. Source pane closure has already succeeded by this point.

By default, retirement kills the source **pane** before work resolution; its window disappears only if this was its last pane. `--keep-window` is permitted only with no active tasks, so a preserved process cannot continue work that was reassigned or failed. It leaves the pane/window and running process in place and preserves the observed process state rather than claiming it was stopped. Retiring an already retired agent is idempotent and retries pane closure if the pane still exists.

Retirement disables automatic restart and clears restart claims. Retired rows are skipped by registered-agent synchronization, registered health checks, and recovery, and registered destinations reject messages, schedules, and task assignments to them. Health still lists all raw tmux panes, so a preserved `--keep-window` pane can receive generic dead/idle warnings even though it is no longer evaluated as a registered agent.

### Manual fallback for external, unmanaged windows

The lower-level recipe remains useful for a shell or external agent that was never registered. Do **not** substitute it for `retire-agent` on a managed/registered agent, because raw capture and `kill-window` do not resolve tasks, schedules, or lifecycle metadata:

```bash
# 1. Capture the complete conversation.
mkdir -p ./registry/logs
LOGFILE="./registry/logs/[session]_[role]_$(date +%Y%m%d_%H%M%S).log"
tmux capture-pane -t [session]:[window] -S - -E - > "$LOGFILE"

# 2. Append a human summary before closing the external window.
{
  echo "=== Agent Summary ==="
  echo "Tasks Completed:"
  echo "Issues Encountered:"
  echo "Handoff Notes:"
} >> "$LOGFILE"

# 3. Close only after confirming the log is usable.
tmux kill-window -t [session]:[window]
```

### Agent Logging Structure
```
./registry/
├── orchestrator.db          # Schema v3: schedules, agents/lifecycle, tasks, audit, heartbeats
├── agent_logs/<agent_id>/   # Integrity-verified managed transcripts and handoffs
├── logs/                    # Optional manual logs for external/unmanaged windows
└── notes/                   # Orchestrator notes and summaries
```

---

## Quality Assurance Protocols

*When to read: acting as PM, reviewing completed work, before any merge.*

### PM Verification Checklist
- [ ] All code has tests
- [ ] Error handling is comprehensive
- [ ] Performance is acceptable
- [ ] Security best practices followed
- [ ] Documentation is updated
- [ ] No technical debt introduced

### Continuous Verification
PMs should implement:
1. Code review before any merge
2. Test coverage monitoring
3. Performance benchmarking
4. Security scanning
5. Documentation audits

---

## Critical Lessons Learned

*When to read: a tmux command did not do what you expected, before debugging any failed command.*

### Tmux Window Management Mistakes and Solutions

#### Mistake 1: Wrong Directory When Creating Windows
**What Went Wrong**: Created server window without specifying directory, causing uvicorn to run in wrong location (Tmux orchestrator instead of Glacier-Analytics)

**Root Cause**: New tmux windows inherit the working directory from where tmux was originally started, NOT from the current session's active window

**Solution**:
```bash
# Always use -c flag when creating windows
tmux new-window -t session -n "window-name" -c "/correct/path"

# Or immediately cd after creating
tmux new-window -t session -n "window-name"
tmux send-keys -t session:window-name "cd /correct/path" Enter
```

#### Mistake 2: Not Reading Actual Command Output
**What Went Wrong**: Assumed commands like `uvicorn app.main:app` succeeded without checking output

**Root Cause**: Not using `tmux capture-pane` to verify command results

**Solution**:
```bash
# Always check output after running commands
tmux send-keys -t session:window "command" Enter
sleep 2  # Give command time to execute
tmux capture-pane -t session:window -p | tail -50
```

#### Mistake 3: Typing Commands in Already Active Sessions
**What Went Wrong**: Typed "claude" in a window that already had Claude running

**Root Cause**: Not checking window contents before sending commands

**Solution**:
```bash
# Check window contents first
tmux capture-pane -t session:window -S -100 -p
# Look for prompts or active sessions before sending commands
```

#### Mistake 4: Message Text Interpreted as Keys
**What Went Wrong**: Words like "Enter" or "C-c" inside a message were executed as tmux keys instead of typed text

**Solution**: Always send message text with `-l` (literal) and Enter separately - this is built into `send-claude-message.sh`:
```bash
tmux send-keys -t session:window -l "Your message here"
tmux send-keys -t session:window Enter
```

---

## Best Practices for Tmux Orchestration

*When to read: running commands in other windows, creating windows, debugging failures.*

### Pre-Command Checks
1. **Verify Working Directory**
   ```bash
   tmux send-keys -t session:window "pwd" Enter
   tmux capture-pane -t session:window -p | tail -5
   ```

2. **Check Command Availability**
   ```bash
   tmux send-keys -t session:window "which command_name" Enter
   tmux capture-pane -t session:window -p | tail -5
   ```

3. **Check for Virtual Environments**
   ```bash
   tmux send-keys -t session:window "ls -la | grep -E 'venv|env|virtualenv'" Enter
   ```

### Window Creation Workflow
Use `deploy-agent` for a managed Claude/agent window so it also gets stable registration, readiness checks, and optional recovery. The lower-level workflow below remains useful for shell, development-server, and other unmanaged utility windows:
```bash
# 1. Create window with correct directory
tmux new-window -t session -n "descriptive-name" -c "/path/to/project"

# 2. Verify you're in the right place
tmux send-keys -t session:descriptive-name "pwd" Enter
sleep 1
tmux capture-pane -t session:descriptive-name -p | tail -3

# 3. Activate virtual environment if needed
tmux send-keys -t session:descriptive-name "source venv/bin/activate" Enter

# 4. Run your command
tmux send-keys -t session:descriptive-name "your-command" Enter

# 5. Verify it started correctly
sleep 3
tmux capture-pane -t session:descriptive-name -p | tail -20
```

### Debugging Failed Commands
When a command fails:
1. Capture full window output: `tmux capture-pane -t session:window -S -200 -p`
2. Check for common issues:
   - Wrong directory
   - Missing dependencies
   - Virtual environment not activated
   - Permission issues
   - Port already in use

---

## Messaging Patterns

*When to read: composing briefings, coordinating agents, requesting status.*

All messaging goes through `./send-claude-message.sh <target> "message"`. It handles timing, types text literally, adds a short visible unique verification marker, and logs to the audit table. `verified` means the marker was observed in the pane, not that Claude acknowledged or acted on the message; audit outcomes are `verified`, `failed`, and `unverified`. Automatic retry is limited to failures before tmux accepts input; after `Enter`, an uncertain result is never automatically resubmitted. Common patterns:

### 1. Starting Claude and Initial Briefing
For a new managed agent, combine window creation, stable registration, launch readiness, and the initial briefing:
```bash
python3 orchestrator.py deploy-agent project --name frontend \
  --cwd /path/to/frontend --role developer --project frontend \
  --briefing "You are responsible for the frontend codebase. Please start by analyzing the current project structure and identifying any immediate issues."
```
The default command is `claude`; the briefing is sent only after the non-shell process and ready regex checks pass. For an already-running external agent, use `./send-claude-message.sh <target> "briefing"` instead.

### 2. Cross-Agent Coordination
```bash
# Ask frontend agent about API usage
./send-claude-message.sh frontend:0 "Which API endpoints are you currently using from the backend?"

# Share info with backend agent
./send-claude-message.sh backend:0 "Frontend is using /api/v1/campaigns and /api/v1/flows endpoints"
```

### 3. Status Checks
```bash
# Quick status request
./send-claude-message.sh session:0 "Quick status update please"

# Detailed status request
./send-claude-message.sh session:0 "STATUS UPDATE: Please provide: 1) Completed tasks, 2) Current work, 3) Any blockers"
```

### 4. Providing Assistance
```bash
# Share error information
./send-claude-message.sh session:0 "I see in your server window that port 3000 is already in use. Try port 3001 instead."

# Guide stuck agents
./send-claude-message.sh session:0 "The error you're seeing is because the virtual environment isn't activated. Run 'source venv/bin/activate' first."
```

### 5. Heartbeats
Every verified message and successfully delivered check-in records a heartbeat automatically; failed delivery records none. A heartbeat indicates outbound delivery activity, not agent liveness. Manual delivery-activity bookkeeping is also available:
```bash
python3 <orchestrator-dir>/orchestrator.py heartbeat <their-session:window>
```
`orchestrator.py health` uses activity and heartbeats to flag stale windows and also reports failed schedules. After resolving a terminal failure, use `orchestrator.py cancel <id>` to acknowledge it and clear the alert. Do not treat a recent heartbeat as proof that an agent is alive or working.

### Checking for Responses
```bash
# Send message
./send-claude-message.sh session:0 "What's your status?"

# Wait a bit for response
sleep 5

# Check what the agent said
tmux capture-pane -t session:0 -p | tail -50
```
