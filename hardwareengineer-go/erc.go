// ERC checker: validates netlists for shorts, floating pins, GND.
package main

import "strings"

// ERCCheckResult holds ERC results.
type ERCCheckResult struct {
	OK      bool     `json:"ok"`
	Errors  []string `json:"errors"`
	Warnings []string `json:"warnings"`
	Checks  map[string]int `json:"checks"`
}

func ercCheck(circuit Circuit) ERCCheckResult {
	var errors []string
	var warnings []string
	powerInputs := map[string]bool{
		"GND": true, "VCC": true, "VIN": true, "VOUT": true,
		"/GND": true, "/VCC": true, "/VIN": true, "/VOUT": true,
		"5V": true, "3V3": true, "/5V": true, "/3V3": true,
	}

	// Build net -> points map
	nets := map[string][]string{}
	for _, conn := range circuit.Netlist.Connections {
		net := conn.Net
		nets[net] = conn.Points
	}

	// Check 1: floating nets
	for net, points := range nets {
		if len(points) < 2 && !powerInputs[net] {
			errors = append(errors, "floating net: "+net+" has only 1 point: "+strings.Join(points, ","))
		}
	}

	// Check 2: GND must exist
	hasGND := false
	for net := range nets {
		if strings.Contains(net, "GND") {
			hasGND = true
			break
		}
	}
	if !hasGND {
		errors = append(errors, "no GND net defined")
	}

	// Check 3: short circuits (same pin on different nets)
	pinToNets := map[string]map[string]bool{}
	for net, points := range nets {
		for _, p := range points {
			if pinToNets[p] == nil {
				pinToNets[p] = map[string]bool{}
			}
			pinToNets[p][net] = true
		}
	}
	shortCount := 0
	for pin, netSet := range pinToNets {
		if len(netSet) > 1 {
			errors = append(errors, "short circuit: "+pin+" on multiple nets")
			shortCount++
		}
	}

	checks := map[string]int{
		"floating_nets":   len(errors) - shortCount,
		"short_circuits":   shortCount,
		"missing_gnd":      boolToInt(!hasGND),
		"total_errors":     len(errors),
		"total_warnings":   len(warnings),
	}

	return ERCCheckResult{
		OK:       len(errors) == 0,
		Errors:   errors,
		Warnings: warnings,
		Checks:   checks,
	}
}

func boolToInt(b bool) int {
	if b {
		return 1
	}
	return 0
}
