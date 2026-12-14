// Design factory: autonomous mutation -> design -> red-blue review -> ERC -> repeat.
package main

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
)

// FactoryResult holds design factory output.
type FactoryResult struct {
	OK      bool           `json:"ok"`
	Rounds  int            `json:"rounds"`
	Results []FactoryRound `json:"results"`
	Message string         `json:"message"`
}

type FactoryRound struct {
	Round      string `json:"round"`
	Circuit    string `json:"circuit"`
	OK         bool   `json:"ok"`
	Converged  bool   `json:"converged"`
	ERCErrors  int    `json:"ercErrors"`
	Components int    `json:"components"`
	Nets       int    `json:"nets"`
}

var factorySequence = []string{
	"led", "divider", "ldo", "buck", "boost", "timer555", "usb_c",
	"i2c_pullup", "crystal", "relay", "rs485", "bjt_switch", "mosfet_switch",
	"opamp_buffer", "comparator", "buck_dual_output", "hbridge", "lm2596_adj_buck",
	"esd_protection_array", "rc_lowpass", "rc_highpass",
}

func runFactory(rounds int, outDir string) FactoryResult {
	var results []FactoryRound
	allOK := true

	for i := 0; i < rounds && i < len(factorySequence); i++ {
		name := factorySequence[i]
		circuit, ok := getCircuit(name)
		if !ok {
			results = append(results, FactoryRound{Round: name, Circuit: name, OK: false})
			allOK = false
			continue
		}

		erc := ercCheck(circuit)
		review := runRedBlue(circuit, 3)

		results = append(results, FactoryRound{
			Round:      fmt.Sprintf("%d", i+1),
			Circuit:    name,
			OK:         review.OK,
			Converged:  review.Converged,
			ERCErrors:  len(erc.Errors),
			Components: len(circuit.Modules),
			Nets:       len(circuit.Netlist.Connections),
		})

		if !review.OK {
			allOK = false
		}
	}

	// Write output
	os.MkdirAll(outDir, 0755)
	data, _ := json.MarshalIndent(FactoryResult{
		OK:      allOK,
		Rounds:  len(results),
		Results: results,
		Message: "design factory completed",
	}, "", "  ")
	os.WriteFile(filepath.Join(outDir, "factory.json"), data, 0644)

	return FactoryResult{
		OK:      allOK,
		Rounds:  len(results),
		Results: results,
		Message: "design factory completed",
	}
}
