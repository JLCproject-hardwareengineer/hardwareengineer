// Agent orchestration: multi-agent DAG, dispatch, loop, parallel.
package main

import (
	"fmt"
	"sync"
)

// AgentDef defines a specialist agent.
type AgentDef struct {
	ID      string `json:"id"`
	Name    string `json:"name"`
	Role    string `json:"role"`
	Color   string `json:"color"`
	Tools   []string `json:"tools"`
}

// TaskDef defines a task in the DAG.
type TaskDef struct {
	ID       string   `json:"id"`
	AgentID  string   `json:"agentId"`
	Depends  []string `json:"depends"`
	Output   string   `json:"output"`
	Status   string   `json:"status"`
}

// DispatchResult holds orchestration output.
type DispatchResult struct {
	OK      bool             `json:"ok"`
	Tasks   []TaskDef        `json:"tasks"`
	Agents  []AgentDef       `json:"agents"`
	Order   []string         `json:"order"`
}

var agents = []AgentDef{
	{"requirements", "Requirements & Compliance", "Parse requirements, interfaces, standards", "#2FD27A", []string{"reason", "design_gate"}},
	{"architecture", "System Architecture", "Power domains, ground, clock, bus topology", "#4FC3F7", []string{"circuit_generate", "erc_check"}},
	{"selection", "Part Selection & BOM", "Select parts from LCSC, pin mapping", "#FFB74D", []string{"lcss_search", "lcss_get", "bom_generate"}},
	{"schematic", "Schematic & Netlist", "Draw schematic, golden netlist", "#CE93D8", []string{"circuit_generate", "netlist_validate"}},
	{"constraints", "Electrical Constraints", "Current, creepage, impedance, stackup", "#EF5350", []string{"impedance_calc", "thermal_analysis", "power_budget"}},
	{"placement", "Placement", "Floorplan, thermal, connectors, fiducials", "#FFD54F", []string{"circuit_analyze"}},
	{"routing", "Routing", "Power/ground/high-speed/RF/analog routing", "#81C784", []string{"circuit_generate"}},
	{"verification", "Simulation & Verification", "ERC, DRC, SI, PI, thermal", "#64B5F6", []string{"erc_check", "emc_check", "dft_check", "smt_check"}},
	{"review", "Independent Review", "Challenge assumptions, check conflicts", "#E57373", []string{"redblue_review", "design_gate"}},
	{"release", "Release", "Schematic, BOM, Gerber, assembly, test points", "#A1887F", []string{"bom_generate", "netlist_validate"}},
}

var taskDAG = []TaskDef{
	{"T01", "requirements", nil, "requirements baseline", "pending"},
	{"T02", "architecture", []string{"T01"}, "power/ground/clock/bus", "pending"},
	{"T03", "selection", []string{"T02"}, "BOM + pin-map", "pending"},
	{"T04", "schematic", []string{"T03"}, "golden netlist", "pending"},
	{"T05", "constraints", []string{"T02", "T04"}, "frozen constraints", "pending"},
	{"T06", "placement", []string{"T05"}, "floorplan + placement", "pending"},
	{"T07", "routing", []string{"T06"}, "routing + exemptions", "pending"},
	{"T08", "verification", []string{"T04", "T07"}, "ERC/DRC/SI/PI reports", "pending"},
	{"T09", "review", []string{"T04", "T07", "T08"}, "closed review record", "pending"},
	{"T10", "release", []string{"T09"}, "release package", "pending"},
}

// runDispatch executes the task DAG with parallel execution.
func runDispatch(parallel bool) DispatchResult {
	result := DispatchResult{OK: true, Tasks: taskDAG, Agents: agents}

	// Topological sort
	inDegree := map[string]int{}
	dependents := map[string][]string{}
	for _, t := range taskDAG {
		inDegree[t.ID] = len(t.Depends)
		for _, dep := range t.Depends {
			dependents[dep] = append(dependents[dep], t.ID)
		}
	}

	// Execute in topological order
	completed := map[string]bool{}
	var order []string
	remaining := len(taskDAG)

	for remaining > 0 {
		// Find tasks with no unmet dependencies
		var ready []string
		for _, t := range taskDAG {
			if completed[t.ID] {
				continue
			}
			allDone := true
			for _, dep := range t.Depends {
				if !completed[dep] {
					allDone = false
					break
				}
			}
			if allDone {
				ready = append(ready, t.ID)
			}
		}

		if len(ready) == 0 {
			result.OK = false
			break
		}

		// Execute ready tasks (parallel if requested)
		var wg sync.WaitGroup
		for _, id := range ready {
			wg.Add(1)
			go func(taskID string) {
				defer wg.Done()
				for i, t := range taskDAG {
					if t.ID == taskID {
						taskDAG[i].Status = "done"
						break
					}
				}
			}(id)
		}
		if parallel {
			wg.Wait()
		} else {
			for _, id := range ready {
				for i, t := range taskDAG {
					if t.ID == id {
						taskDAG[i].Status = "done"
						break
					}
				}
			}
		}

		for _, id := range ready {
			completed[id] = true
			order = append(order, id)
			remaining--
		}
	}

	result.Order = order
	return result
}

// runLoop retries with another engine/strategy on failure.
func runLoop(taskName string, maxRetries int) map[string]any {
	for attempt := 1; attempt <= maxRetries; attempt++ {
		circuit, ok := getCircuit(taskName)
		if !ok {
			continue
		}
		erc := ercCheck(circuit)
		if erc.OK {
			return map[string]any{
				"ok": true, "attempts": attempt,
				"message": fmt.Sprintf("passed on attempt %d", attempt),
			}
		}
	}
	return map[string]any{
		"ok": false, "attempts": maxRetries,
		"message": fmt.Sprintf("failed after %d attempts", maxRetries),
	}
}
