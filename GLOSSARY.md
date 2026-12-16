# AgentOS

AgentOS runs a team of AI agents on the user's own computer to plan and build software in the user's repository. These are the words for its parts: use them in docs, plans and conversation.

## Language

### Projects and work

**Project**:
The overall work the user wants AgentOS to complete, in one local git repository.

**Plan**:
The steps the **Master Agent** creates to complete a **Project**. The user approves it before AgentOS starts executing it.

**Task**:
One individual piece of work from a **Plan**, assigned to a suitable **Specialist**.

### AgentOS itself

**Pillar**:
One of the five core system components that manage and support AgentOS operations: Master Agent, Session Manager, Feedback Agent, MultiAgent Manager and Repo Manager. A Pillar is part of AgentOS itself, not an **Agent**: the Master Agent and Feedback Agent are called Agents only because they use AI models.

**Master Agent**:
The **Pillar** that plans each **Project** and decides what happens next. It uses an AI model to help plan, and it cannot edit project files or run commands itself.

**Session Manager**:
The **Pillar** that manages every **Session**. It starts and monitors Sessions, enforces their **Cost limits**, records checkpoints, and supports recovery when a Session is interrupted.

**Feedback Agent**:
The **Pillar** that checks whether a **Specialist**'s work is good enough, by reviewing the code with an AI model and running tests.

**MultiAgent Manager**:
The **Pillar** that decides which **Agent instance** handles each **Task**. It installs **Agent packages**, proposes the **Project**'s **Roster**, recruits Agent instances, and assigns Tasks to them.

**Repo Manager**:
The **Pillar** that manages the user's Git repository. It creates a separate Git worktree for each **Task**, controls which files the Task can change, checks the changes, integrates completed work, and delivers it only after the user's approval.

### Agents

**Agent**:
A lasting identity with a role and a name, such as frontend-developer. Its history carries across **Projects**.

**Agent version**:
One fixed definition of an **Agent**: its instructions, skills, tools, permissions and resources. It never changes: improvements and installs create new versions.

**Agent instance**:
An **Agent version** given a seat on one **Project**. It can have its own optional budget limit, inside the **Project budget**.

**Specialist**:
An **Agent** that does a project's hands-on work in a role, such as Frontend Developer or QA Engineer.
_Avoid_: worker (in product language)

**Capability**:
A skill a **Specialist** declares and a **Task** requires, such as react or api-design. It says what the Specialist can do, never what it is allowed to do.
_Avoid_: skill (a skill is instructions inside an **Agent package**), permission

**Tool permission**:
An action a **Session** is allowed to perform, such as writing files or running commands. It is granted per Session and never follows from a **Capability**.
_Avoid_: capability

**Workforce**:
All the **Specialists** installed and available on the user's computer.

**Roster**:
The **Specialists** selected for one **Project**. The user approves it together with the **Plan**.

### Models and runtimes

**Model provider**:
A company or service that serves AI models, such as Anthropic or OpenAI, and decides how users may sign in to use them.
_Avoid_: vendor, backend

**Agent runtime**:
The program that runs an AI model's working loop and tools for one **Session**, such as the Claude Agent SDK. It is not the model, and it is not an **Agent**.
_Avoid_: harness, engine

**Model tier**:
A class of model (fast, default or deep) that an **Agent version** or a **Pillar** asks for. Each **Model provider** maps a tier to one of its models.
_Avoid_: model name (in plans and packages)

### Running and spending

**Session**:
One bounded execution of an AI model: a **Specialist** working on a **Task**, or a **Pillar** performing a model-powered operation such as planning or review. What a Session can access and do decides where it runs: one that edits or reviews project code, or runs commands, runs in its own isolated container.

**Project budget**:
The total amount the user allows AgentOS to spend on one **Project**. It is the overall limit.

**Cost limit**:
The most one **Session** may spend. When a Session reaches it, the Session ends as "Cost limit reached" and AgentOS asks the user before spending more.
_Avoid_: session budget

**Checkpoint**:
A saved point in a **Session**'s progress that work can be recovered from. When the Session works on a **Task**, the Checkpoint also saves the Task's code changes in its **Worktree**.
_Avoid_: save point

### Repository work

**Worktree**:
The separate working copy of the user's repository that one **Task** works in, on its own branch made from the **Integration branch**. The Task may change only its allowed files there.
_Avoid_: workspace, sandbox (in product language)

**Integration branch**:
The branch, one per **Project**, where AgentOS merges each finished **Task**'s work. The user's own branch stays untouched until **Delivery**.

**Delivery**:
Moving the work merged into a **Project**'s **Integration branch** into the user's own branch. It happens only with the user's approval and never touches files the user is working on.
_Avoid_: deploy, release, push

### Sharing agents

**Agent package**:
A folder containing everything needed to define a **Specialist**, such as its instructions, skills, permissions and workflows. Installing one creates an **Agent version**.

**AgentOS Hub**:
A planned website where people share and discover **Agent packages**. It distributes packages and never runs **Agents**: Agents always run locally.
