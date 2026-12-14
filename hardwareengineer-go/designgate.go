// Design gate: validate evidence before claiming correctness.
package main

// DesignGateResult holds gate output.
type DesignGateResult struct {
	OK             bool     `json:"ok"`
	Issues         []string `json:"issues"`
	RequiredChecks []string `json:"requiredChecks"`
	Schema         string   `json:"schema"`
}

var requiredChecks = []string{"erc", "drc", "netlist", "bom", "power_domains", "dfm", "dft", "smt"}

func runDesignGate(record map[string]interface{}) DesignGateResult {
	var issues []string
	req := record["requirements"].(map[string]interface{})
	for _, key := range []string{"source", "revision", "approvedBy"} {
		if s, _ := req[key].(string); s == "" {
			issues = append(issues, "requirements."+key+" is empty")
		}
	}
	if b, _ := record["constraintsFrozen"].(bool); !b {
		issues = append(issues, "constraints are not frozen before layout")
	}
	comps, _ := record["components"].([]interface{})
	for i, c := range comps {
		comp, _ := c.(map[string]interface{})
		for _, key := range []string{"ref", "mpn", "source", "reason", "constraint", "verification"} {
			if s, _ := comp[key].(string); s == "" {
				issues = append(issues, "component "+string(rune('0'+i))+" missing "+key)
			}
		}
	}
	checks, _ := record["checks"].(map[string]interface{})
	for _, key := range requiredChecks {
		status := ""
		if s, ok := checks[key].(string); ok {
			status = s
		}
		if status != "pass" && status != "passed" && status != "ok" {
			issues = append(issues, "check "+key+" is "+status)
		}
	}
	if unresolved, _ := record["unresolved"].([]interface{}); len(unresolved) > 0 {
		issues = append(issues, "unresolved items present")
	}
	return DesignGateResult{
		OK: len(issues) == 0, Issues: issues,
		RequiredChecks: requiredChecks, Schema: "hardwareengineer.design-evidence/v1",
	}
}
