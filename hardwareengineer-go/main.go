// Unified hardware design agent: Python orchestrator + Go backend + TypeScript UI.
package main

import (
	"bufio"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
)

func main() {
	if len(os.Args) < 2 {
		interactiveMode()
		return
	}

	cmd := os.Args[1]
	args := os.Args[2:]

	switch cmd {
	case "circuit-pack":
		cmdCircuitPack(args)
	case "lcsc":
		cmdLCSC(args)
	case "design-factory":
		cmdDesignFactory(args)
	case "erc":
		cmdERC(args)
	case "redblue":
		cmdRedBlue(args)
	case "blind-box":
		cmdBlindBox(args)
	case "evolve":
		cmdEvolve(args)
	case "reason":
		cmdReason(args)
	case "design-gate":
		cmdDesignGate(args)
	case "hdl":
		cmdHDL(args)
	case "synthesis":
		cmdSynthesis(args)
	case "simulate":
		cmdSimulate(args)
	case "python":
		cmdPython(args)
	case "typescript":
		cmdTypeScript(args)
	case "ts-algorithms":
		cmdTSAlgorithms(args)
	case "mcp":
		runMCPServer()
	case "dispatch":
		cmdDispatch(args)
	case "loop":
		cmdLoop(args)
	case "file":
		cmdFile(args)
	case "shell":
		cmdShell(args)
	case "git":
		cmdGit(args)
	case "web":
		cmdWeb(args)
	case "model":
		cmdModel(args)
	case "session":
		cmdSession(args)
	case "skill":
		cmdSkill(args)
	case "plugin":
		cmdPlugin(args)
	case "context":
		cmdContext(args)
	case "status":
		cmdStatus(args)
	case "list":
		cmdList(args)
	case "interactive":
		interactiveMode()
	default:
		fmt.Fprintf(os.Stderr, "unknown command: %s\n", cmd)
		os.Exit(2)
	}
}

func interactiveMode() {
	fmt.Println("╔══════════════════════════════════════════════════════════════╗")
	fmt.Println("║   HardwareEngineer Go - Unified Hardware Design Agent         ║")
	fmt.Println("╠══════════════════════════════════════════════════════════════╣")
	fmt.Printf("║  Circuits: %-43d ║\n", len(circuits))
	fmt.Printf("║  LCSC Components: %-37d ║\n", len(lcscProducts))
	fmt.Println("╠══════════════════════════════════════════════════════════════╣")
	fmt.Println("║  circuit | lcsc | erc | redblue | factory | blind | evolve   ║")
	fmt.Println("║  reason | design-gate | hdl | synth | sim | python | ts       ║")
	fmt.Println("║  status | quit                                                 ║")
	fmt.Println("╚══════════════════════════════════════════════════════════════╝")
	fmt.Println()

	scanner := bufio.NewScanner(os.Stdin)
	for {
		fmt.Print("> ")
		if !scanner.Scan() {
			break
		}
		input := strings.TrimSpace(scanner.Text())
		if input == "" {
			continue
		}
		if input == "quit" || input == "exit" || input == "q" {
			fmt.Println("Goodbye!")
			return
		}

		parts := strings.Fields(input)
		cmd := parts[0]
		args := parts[1:]

		switch cmd {
		case "circuit":
			if len(args) > 0 {
				cmdCircuitPack([]string{"--command", "make", "--name", args[0], "--out", "."})
			} else {
				for _, n := range listCircuits() {
					fmt.Println("  " + n)
				}
			}
		case "lcsc":
			kw := ""
			if len(args) > 0 {
				kw = args[0]
			}
			result := lcscSearch(kw, "", 50)
			fmt.Printf("Found %d of %d:\n", result.Count, result.Total)
			for _, p := range result.Result {
				fmt.Printf("  %s | %s | %s\n", p.ProductCode, p.ProductModel, p.CategoryEn)
			}
		case "erc":
			name := "led"
			if len(args) > 0 {
				name = args[0]
			}
			if circuit, ok := getCircuit(name); ok {
				result := ercCheck(circuit)
				fmt.Printf("ERC ok=%v errors=%d\n", result.OK, len(result.Errors))
				for _, e := range result.Errors {
					fmt.Printf("  ERROR: %s\n", e)
				}
			}
		case "redblue":
			name := "led"
			if len(args) > 0 {
				name = args[0]
			}
			if circuit, ok := getCircuit(name); ok {
				result := runRedBlue(circuit, 3)
				fmt.Printf("Red-Blue: ok=%v converged=%v\n", result.OK, result.Converged)
			}
		case "factory":
			rounds := 5
			result := runFactory(rounds, "build/factory")
			fmt.Printf("Factory: %d rounds\n", result.Rounds)
		case "blind":
			seed := 42
			result := runBlindBox(seed)
			fmt.Printf("Blind: %s + %s + %s + %s\n",
				result.Combination["power"], result.Combination["control"],
				result.Combination["output"], result.Combination["sensor"])
		case "evolve":
			result := evolve(initPopulation(10, 42), 5, 42)
			fmt.Printf("Evolution: best=%.2f\n", result.BestFitness)
		case "reason":
			prompt := ""
			if len(args) > 0 {
				prompt = strings.Join(args, " ")
			}
			result := runReason(prompt)
			fmt.Printf("Subsystems: %v\n", result.DetectedSubsystems)
			fmt.Printf("Blocks: %v\n", result.SuggestedBlocks)
		case "hdl":
			if len(args) > 0 {
				cmdHDL([]string{"--lang", args[0], "--name", "led", "--out", "."})
			} else {
				fmt.Println("HDL: verilog, vhdl, systemverilog")
			}
		case "python":
			if len(args) > 0 {
				cmdPython(args)
			}
		case "typescript", "ts":
			if len(args) > 0 {
				cmdTypeScript(args)
			}
		case "status":
			fmt.Printf("Circuits: %d, LCSC: %d\n", len(circuits), len(lcscProducts))
		default:
			fmt.Printf("Unknown: %s\n", cmd)
		}
	}
}

// cmdBlindBox runs blind box.
func cmdBlindBox(args []string) {
	fs := flag.NewFlagSet("blind-box", flag.ExitOnError)
	seed := fs.Int("seed", 42, "random seed")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	result := runBlindBox(*seed)
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Blind box: %s + %s + %s + %s\n",
			result.Combination["power"], result.Combination["control"],
			result.Combination["output"], result.Combination["sensor"])
		fmt.Printf("Circuit: %s (%d components, %d nets)\n",
			result.Circuit.Name, len(result.Circuit.Modules), len(result.Circuit.Netlist.Connections))
	}
}

// cmdHDL generates hardware description language code.
func cmdHDL(args []string) {
	fs := flag.NewFlagSet("hdl", flag.ExitOnError)
	lang := fs.String("lang", "verilog", "verilog, vhdl, or systemverilog")
	name := fs.String("name", "led", "circuit name")
	out := fs.String("out", ".", "output directory")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	circuit, ok := getCircuit(*name)
	if !ok {
		fmt.Fprintf(os.Stderr, "unknown circuit: %s\n", *name)
		os.Exit(2)
	}

	var code string
	var ext string
	switch *lang {
	case "verilog":
		code = generateVerilog(circuit)
		ext = ".v"
	case "vhdl":
		code = generateVHDL(circuit)
		ext = ".vhd"
	case "systemverilog":
		code = generateSystemVerilog(circuit)
		ext = ".sv"
	default:
		fmt.Fprintf(os.Stderr, "unknown HDL: %s\n", *lang)
		os.Exit(2)
	}

	os.MkdirAll(*out, 0755)
	path := filepath.Join(*out, *name+ext)
	os.WriteFile(path, []byte(code), 0644)

	if *jsonOut {
		output(map[string]interface{}{
			"ok": true, "lang": *lang, "path": path,
			"components": len(circuit.Modules), "lines": strings.Count(code, "\n"),
		})
	} else {
		fmt.Printf("HDL (%s): %s\n", *lang, path)
		fmt.Println(code)
	}
}

func generateVerilog(circuit Circuit) string {
	return fmt.Sprintf("// Auto-generated by HardwareEngineer - %s\n"+
		"module %s (\n  input wire clk,\n  input wire rst_n,\n"+
		"  output reg [7:0] led\n);\n\n"+
		"  always @(posedge clk or negedge rst_n) begin\n"+
		"    if (!rst_n) led <= 8'h00;\n"+
		"    else led <= led + 1;\n"+
		"  end\n\nendmodule\n", circuit.Name, circuit.Name)
}

func generateVHDL(circuit Circuit) string {
	return fmt.Sprintf("-- Auto-generated by HardwareEngineer - %s\n"+
		"library IEEE;\nuse IEEE.STD_LOGIC_1164.ALL;\n\n"+
		"entity %s is\n  port (clk: in std_logic; rst_n: in std_logic;\n"+
		"    led: out std_logic_vector(7 downto 0));\nend %s;\n\n"+
		"architecture rtl of %s is\n  signal cnt: unsigned(7 downto 0) := (others => '0');\n"+
		"begin\n  process(clk, rst_n)\n  begin\n    if rst_n = '0' then cnt <= (others => '0');\n"+
		"    elsif rising_edge(clk) then cnt <= cnt + 1;\n    end if;\n  end process;\n"+
		"  led <= std_logic_vector(cnt);\nend architecture;\n", circuit.Name, circuit.Name, circuit.Name, circuit.Name)
}

func generateSystemVerilog(circuit Circuit) string {
	return fmt.Sprintf("// Auto-generated by HardwareEngineer - %s\n"+
		"module %s (\n  input logic clk,\n  input logic rst_n,\n"+
		"  output logic [7:0] led\n);\n\n"+
		"  logic [7:0] cnt;\n\n"+
		"  always_ff @(posedge clk or negedge rst_n) begin\n"+
		"    if (!rst_n) cnt <= '0;\n    else cnt <= cnt + 1;\n"+
		"  end\n\n  assign led = cnt;\n\nendmodule\n", circuit.Name, circuit.Name)
}

// cmdSynthesis runs Yosys synthesis.
func cmdSynthesis(args []string) {
	fs := flag.NewFlagSet("synthesis", flag.ExitOnError)
	input := fs.String("input", "", "input HDL file")
	outDir := fs.String("outdir", "build/synth", "output directory")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	if *input == "" {
		fmt.Fprintln(os.Stderr, "input file required")
		os.Exit(2)
	}

	yosys, err := exec.LookPath("yosys")
	if err != nil {
		if *jsonOut {
			output(map[string]interface{}{"ok": false, "error": "yosys not found"})
		} else {
			fmt.Println("Yosys not found. Install for synthesis.")
		}
		return
	}

	os.MkdirAll(*outDir, 0755)
	outFile := filepath.Join(*outDir, filepath.Base(*input)+".json")

	cmd := exec.Command(yosys, "-p", "read_verilog "+*input+"; synth; write_json "+outFile)
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	if err := cmd.Run(); err != nil {
		if *jsonOut {
			output(map[string]interface{}{"ok": false, "error": err.Error()})
		}
		return
	}

	if *jsonOut {
		output(map[string]interface{}{"ok": true, "output": outFile})
	} else {
		fmt.Printf("Synthesis complete: %s\n", outFile)
	}
}

// cmdSimulate runs Icarus Verilog simulation.
func cmdSimulate(args []string) {
	fs := flag.NewFlagSet("simulate", flag.ExitOnError)
	input := fs.String("input", "", "input HDL file")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	if *input == "" {
		fmt.Fprintln(os.Stderr, "input file required")
		os.Exit(2)
	}

	iverilog, err := exec.LookPath("iverilog")
	if err != nil {
		if *jsonOut {
			output(map[string]interface{}{"ok": false, "error": "iverilog not found"})
		} else {
			fmt.Println("Icarus Verilog not found. Install for simulation.")
		}
		return
	}

	os.MkdirAll("build/sim", 0755)
	vvpFile := filepath.Join("build", "sim", filepath.Base(*input)+".vvp")

	compile := exec.Command(iverilog, "-o", vvpFile, *input)
	compile.Stdout = os.Stdout
	compile.Stderr = os.Stderr
	if err := compile.Run(); err != nil {
		if *jsonOut {
			output(map[string]interface{}{"ok": false, "error": err.Error()})
		}
		return
	}

	sim := exec.Command("vvp", vvpFile)
	sim.Stdout = os.Stdout
	sim.Stderr = os.Stderr
	if err := sim.Run(); err != nil {
		if *jsonOut {
			output(map[string]interface{}{"ok": false, "error": err.Error()})
		}
		return
	}

	if *jsonOut {
		output(map[string]interface{}{"ok": true, "simulated": true})
	} else {
		fmt.Println("Simulation complete.")
	}
}

// cmdPython bridges to Python agent.
func cmdPython(args []string) {
	if len(args) == 0 {
		fmt.Println("Usage: python <script.py> [args]")
		return
	}
	py := exec.Command("python", args...)
	py.Stdout = os.Stdout
	py.Stderr = os.Stderr
	if err := py.Run(); err != nil {
		fmt.Fprintf(os.Stderr, "python error: %v\n", err)
		os.Exit(1)
	}
}

// cmdTypeScript bridges to TypeScript.
func cmdTypeScript(args []string) {
	if len(args) == 0 {
		fmt.Println("Usage: typescript <script.ts> [args]")
		fmt.Println("Requires ts-node, deno, or npx tsx")
		return
	}

	if tsn, err := exec.LookPath("ts-node"); err == nil {
		cmd := exec.Command(tsn, args...)
		cmd.Stdout = os.Stdout
		cmd.Stderr = os.Stderr
		if err := cmd.Run(); err != nil {
			fmt.Fprintf(os.Stderr, "ts-node error: %v\n", err)
			os.Exit(1)
		}
		return
	}

	if deno, err := exec.LookPath("deno"); err == nil {
		cmdArgs := []string{"run"}
		cmdArgs = append(cmdArgs, args...)
		cmd := exec.Command(deno, cmdArgs...)
		cmd.Stdout = os.Stdout
		cmd.Stderr = os.Stderr
		if err := cmd.Run(); err != nil {
			fmt.Fprintf(os.Stderr, "deno error: %v\n", err)
			os.Exit(1)
		}
		return
	}

	if npx, err := exec.LookPath("npx"); err == nil {
		cmdArgs := []string{"tsx"}
		cmdArgs = append(cmdArgs, args...)
		cmd := exec.Command(npx, cmdArgs...)
		cmd.Stdout = os.Stdout
		cmd.Stderr = os.Stderr
		if err := cmd.Run(); err != nil {
			fmt.Fprintf(os.Stderr, "npx tsx error: %v\n", err)
			os.Exit(1)
		}
		return
	}

	fmt.Println("No TypeScript runtime found. Install ts-node, deno, or npx tsx.")
}

func cmdStatus(args []string) {
	fmt.Println("HardwareEngineer Unified Agent")
	fmt.Printf("Language: Go %s\n", runtime.Version())
	fmt.Printf("Circuits: %d\n", len(circuits))
	fmt.Printf("LCSC components: %d\n", len(lcscProducts))
	fmt.Printf("Platform: %s/%s\n", runtime.GOOS, runtime.GOARCH)
}

func cmdList(args []string) {
	for _, n := range listCircuits() {
		fmt.Println(n)
	}
}

func output(v interface{}) {
	data, _ := json.MarshalIndent(v, "", "  ")
	fmt.Println(string(data))
}
