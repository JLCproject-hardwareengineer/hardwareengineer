// Command implementations for circuit-pack, lcsc, design-factory, erc, redblue, evolve, reason, design-gate.
package main

import (
	"flag"
	"fmt"
	"os"
	"path/filepath"
)

func cmdCircuitPack(args []string) {
	fs := flag.NewFlagSet("circuit-pack", flag.ExitOnError)
	command := fs.String("command", "list", "list or make")
	name := fs.String("name", "", "circuit name for make")
	out := fs.String("out", ".", "output directory")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	if *command == "list" {
		names := listCircuits()
		if *jsonOut {
			output(map[string]interface{}{"ok": true, "count": len(names), "circuits": names})
		} else {
			fmt.Printf("Circuits (%d):\n", len(names))
			for _, n := range names {
				fmt.Printf("  %s\n", n)
			}
		}
		return
	}

	if *name == "" {
		fmt.Fprintln(os.Stderr, "name required for make")
		os.Exit(2)
	}

	circuit, ok := getCircuit(*name)
	if !ok {
		fmt.Fprintf(os.Stderr, "unknown circuit: %s\n", *name)
		os.Exit(2)
	}

	os.MkdirAll(*out, 0755)
	svgPath := filepath.Join(*out, *name+".svg")
	svg := fmt.Sprintf(`<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600">
<text x="400" y="300" text-anchor="middle" font-size="24">%s</text>
<text x="400" y="340" text-anchor="middle" font-size="14">%d components, %d nets</text>
</svg>`, *name, len(circuit.Modules), len(circuit.Netlist.Connections))
	os.WriteFile(svgPath, []byte(svg), 0644)

	if *jsonOut {
		output(map[string]interface{}{
			"ok": true, "name": *name, "schematic": svgPath,
			"components": len(circuit.Modules), "nets": len(circuit.Netlist.Connections),
		})
	} else {
		fmt.Printf("Circuit: %s\nComponents: %d\nNets: %d\nSVG: %s\n",
			*name, len(circuit.Modules), len(circuit.Netlist.Connections), svgPath)
	}
}

func cmdLCSC(args []string) {
	fs := flag.NewFlagSet("lcsc", flag.ExitOnError)
	command := fs.String("command", "status", "search, get, or status")
	keyword := fs.String("keyword", "", "search keyword")
	category := fs.String("category", "", "filter by category")
	code := fs.String("code", "", "product code for get")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	switch *command {
	case "search":
		result := lcscSearch(*keyword, *category, 50)
		if *jsonOut {
			output(result)
		} else {
			fmt.Printf("Found %d of %d components:\n", result.Count, result.Total)
			for _, p := range result.Result {
				fmt.Printf("  %s | %s | %s | %s\n", p.ProductCode, p.ProductModel, p.CategoryEn, p.Description)
			}
		}
	case "get":
		result := lcscGet(*code)
		if *jsonOut {
			output(result)
		} else {
			if result["ok"].(bool) {
				p := result["product"].(Product)
				fmt.Printf("%s | %s | %s\n", p.ProductCode, p.ProductModel, p.Description)
			} else {
				fmt.Println(result["error"])
			}
		}
	default:
		result := lcscStatus()
		if *jsonOut {
			output(result)
		} else {
			fmt.Printf("Total components: %d\n", result["total"])
			cats := result["categories"].(map[string]int)
			for cat, cnt := range cats {
				fmt.Printf("  %s: %d\n", cat, cnt)
			}
		}
	}
}

func cmdDesignFactory(args []string) {
	fs := flag.NewFlagSet("design-factory", flag.ExitOnError)
	rounds := fs.Int("rounds", 20, "number of rounds")
	out := fs.String("out", "build/factory", "output directory")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	result := runFactory(*rounds, *out)
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Design factory: %d rounds\n", result.Rounds)
		for _, r := range result.Results {
			status := "PASS"
			if !r.OK {
				status = "FAIL"
			}
			fmt.Printf("  R%s: %s -> %s (erc=%d, comp=%d, nets=%d)\n",
				r.Round, r.Circuit, status, r.ERCErrors, r.Components, r.Nets)
		}
	}
}

func cmdERC(args []string) {
	fs := flag.NewFlagSet("erc", flag.ExitOnError)
	name := fs.String("name", "led", "circuit name")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	circuit, ok := getCircuit(*name)
	if !ok {
		fmt.Fprintf(os.Stderr, "unknown circuit: %s\n", *name)
		os.Exit(2)
	}

	result := ercCheck(circuit)
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("ERC: ok=%v\n", result.OK)
		for _, e := range result.Errors {
			fmt.Printf("  ERROR: %s\n", e)
		}
	}
}

func cmdRedBlue(args []string) {
	fs := flag.NewFlagSet("redblue", flag.ExitOnError)
	name := fs.String("name", "led", "circuit name")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	circuit, ok := getCircuit(*name)
	if !ok {
		fmt.Fprintf(os.Stderr, "unknown circuit: %s\n", *name)
		os.Exit(2)
	}

	result := runRedBlue(circuit, 3)
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Red-Blue: ok=%v converged=%v\n", result.OK, result.Converged)
		fmt.Printf("Message: %s\n", result.Message)
	}
}

func cmdEvolve(args []string) {
	fs := flag.NewFlagSet("evolve", flag.ExitOnError)
	gens := fs.Int("generations", 10, "number of generations")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	result := evolve(initPopulation(10, 42), *gens, 42)
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Evolution: %d generations, best fitness: %.2f\n", result.Generations, result.BestFitness)
		if result.BestIndividual != nil {
			for k, v := range result.BestIndividual.Genes {
				fmt.Printf("  %s: %s\n", k, v)
			}
		}
	}
}

func cmdReason(args []string) {
	fs := flag.NewFlagSet("reason", flag.ExitOnError)
	prompt := fs.String("prompt", "", "hardware requirement")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	result := runReason(*prompt)
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Subsystems: %v\n", result.DetectedSubsystems)
		fmt.Printf("Suggested blocks: %v\n", result.SuggestedBlocks)
		fmt.Printf("Block count: %d\n", result.BlockCount)
	}
}

func cmdDesignGate(args []string) {
	fs := flag.NewFlagSet("design-gate", flag.ExitOnError)
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	record := map[string]interface{}{
		"requirements":     map[string]interface{}{},
		"constraintsFrozen": false,
		"components":       []interface{}{},
		"checks":          map[string]interface{}{},
		"unresolved":       []interface{}{},
	}
	result := runDesignGate(record)
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Design gate: ok=%v\n", result.OK)
		for _, issue := range result.Issues {
			fmt.Printf("  ISSUE: %s\n", issue)
		}
	}
}
