// Package tasks holds the user's draft/queued/running task list. Nothing here starts an agent: the
// launcher does that, and only for tasks the user approved.
package tasks

// State of a task.
type State string

const (
	Draft     State = "draft"
	Queued    State = "queued"
	Running   State = "running"
	Done      State = "done"
	Cancelled State = "cancelled"
)

// Version is the schema version written to the store.
const Version = 1

// Task is one unit of work for an agent.
type Task struct {
	ID         string   `json:"id"`
	Title      string   `json:"title"`
	Prompt     string   `json:"prompt"`
	Project    string   `json:"project"` // absolute directory
	Agent      string   `json:"agent,omitempty"`
	Mode       string   `json:"mode,omitempty"` // permission mode, e.g. "plan"
	MemMB      int      `json:"mem_mb,omitempty"`
	FirstSkill string   `json:"first_skill,omitempty"`
	DoneWhen   string   `json:"done_when,omitempty"`
	State      State    `json:"state"`
	Schedule   string   `json:"schedule,omitempty"` // e.g. "every 1d at 02:00": makes this task a recurring template
	NextRun    int64    `json:"next_run,omitempty"` // unix time the template next spawns a queued copy
	DependsOn  []string `json:"depends_on,omitempty"`
	CreatedAt  int64    `json:"created_at"`
	SessionID  string   `json:"session_id,omitempty"` // set when started
	Tmux       string   `json:"tmux,omitempty"`       // tmux session of the running agent
	ConfigDir  string   `json:"config_dir,omitempty"` // CLAUDE_CONFIG_DIR of the account to run under
	Account    string   `json:"account,omitempty"`    // that account's display name (exported as XERM_ACCOUNT)
	Model      string   `json:"model,omitempty"`      // opencode only: provider/model, e.g. opencode/deepseek-v4.1-flash-free
	Resume     string   `json:"resume,omitempty"`     // existing session id to continue (interactive starts)
	StartedAt  int64    `json:"started_at,omitempty"`
	Progress   string   `json:"progress,omitempty"` // latest note from the agent working on it (one line, 500 characters)
	ProgressAt int64    `json:"progress_at,omitempty"`
}

var allowed = map[State][]State{
	Draft:   {Queued, Cancelled},
	Queued:  {Draft, Running, Cancelled},
	Running: {Done, Cancelled},
}

// CanMove reports whether a task may change from one state to another.
func CanMove(from, to State) bool {
	for _, s := range allowed[from] {
		if s == to {
			return true
		}
	}
	return false
}
