// Package session defines the data model shared by the transcript parser, the
// store, the daemon and the CLI.
package session

// Status is what an agent session is doing right now.
type Status string

const (
	Working Status = "working"
	Waiting Status = "waiting" // needs the user: pending tool, or silent mid-turn
	Done    Status = "done"
	Idle    Status = "idle"
)

// Pending is a tool call that has been issued but has no result yet.
type Pending struct {
	ID      string  `json:"id"`
	Summary string  `json:"summary"`
	TS      float64 `json:"ts"`
}

// Task is one step of the agent's plan.
type Task struct {
	Subject string `json:"subject"`
	Status  string `json:"status"` // pending | in_progress | completed
}

// Method describes how an agent is working: the facts shown in the Method panel.
type Method struct {
	Mode          string                    `json:"mode"`
	Model         string                    `json:"model"`
	Skills        map[string]int            `json:"skills"`
	MCP           map[string]map[string]int `json:"mcp"` // server -> tool -> calls
	SubAgents     map[string]int            `json:"sub_agents"`
	Hooks         map[string]int            `json:"hooks"`
	ContextTokens int                       `json:"context_tokens"`
}

// Session is the state of one agent session, built incrementally from its transcript.
type Session struct {
	ID, CWD, Branch, Title, Prompt, Text string
	FirstTS, LastTS                      float64
	Pending                              *Pending
	Turn                                 string // "", "working", "done"
	Tasks                                []Task
	TaskIDs                              map[string]int // plan task id -> index in Tasks
	NextTaskID                           int
	ToolCalls                            int
	Buckets                              map[int64]int // unix/600 slot -> tool calls
	Files                                []string      // files the agent edited or wrote (unique, in order)
	Method                               Method
}

// View is the read-only snapshot sent to clients.
type View struct {
	SID        string   `json:"sid"`
	Agent      string   `json:"agent"`
	Project    string   `json:"project"`
	CWD        string   `json:"cwd"`
	Branch     string   `json:"branch"`
	Title      string   `json:"title"`
	Prompt     string   `json:"prompt"`
	Text       string   `json:"text"`
	Status     Status   `json:"status"`
	AgeSec     int      `json:"age"`
	ToolCalls  int      `json:"tool_calls"`
	FirstTS    int64    `json:"first_ts"`
	LastTS     int64    `json:"last_ts"`
	Now        *Pending `json:"now"`
	NowSecs    int      `json:"now_secs"`
	Tasks      []Task   `json:"tasks"`
	Activity   []int    `json:"activity"` // tool calls per 10-minute slot, last 12 h, oldest first
	Files      []string `json:"files"`
	Method     Method   `json:"method"`
	ResumeCmd  string   `json:"resume_cmd"`
	ContextPct float64  `json:"context_pct,omitempty"` // share of the context window in use (from the status-line tap)
	CostUSD    float64  `json:"cost_usd,omitempty"`    // session cost so far (from the status-line tap)
	Subagents  int      `json:"subagents,omitempty"`   // background agents this session still has running
	Live       bool     `json:"live,omitempty"`        // a claude process for this session is running right now
	MemMB      int      `json:"mem_mb,omitempty"`      // its resident memory
	Account    string   `json:"account,omitempty"`     // which Claude account (config folder) the transcript lives under
}
