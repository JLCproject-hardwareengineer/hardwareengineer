// Circuit generators: loads 141 circuits from JSON data file.
package main

import (
	"encoding/json"
	"os"
	"sort"
)

var circuits = map[string]func() Circuit{}

func init() {
	// Load circuits from JSON data file
	data, err := os.ReadFile("circuits_data.json")
	if err == nil {
		var raw []struct {
			Name    string             `json:"name"`
			Modules map[string]Module  `json:"modules"`
			Netlist Netlist            `json:"netlist"`
		}
		if json.Unmarshal(data, &raw) == nil {
			for _, c := range raw {
				name := c.Name
				modules := c.Modules
				netlist := c.Netlist
				circuits[name] = func() Circuit {
					return Circuit{Name: name, OK: true, Modules: modules, Netlist: netlist}
				}
			}
		}
	}
}

// getCircuit returns a circuit by name.
func getCircuit(name string) (Circuit, bool) {
	if fn, ok := circuits[name]; ok {
		return fn(), true
	}
	return Circuit{}, false
}

// listCircuits returns all circuit names sorted.
func listCircuits() []string {
	names := make([]string, 0, len(circuits))
	for name := range circuits {
		names = append(names, name)
	}
	sort.Strings(names)
	return names
}
