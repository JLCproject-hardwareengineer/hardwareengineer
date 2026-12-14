// TypeScript algorithms: circuit analysis, ERC, netlist validation, BOM generation.
// This file provides Go-callable TypeScript algorithm stubs.
package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
)

// cmdTSAlgorithms runs TypeScript algorithm scripts.
func cmdTSAlgorithms(args []string) {
	if len(args) == 0 {
		fmt.Println("TypeScript algorithms:")
		fmt.Println("  erc-check.ts     - Static netlist ERC")
		fmt.Println("  netlist-validate.ts - Netlist consistency check")
		fmt.Println("  bom-gen.ts      - BOM generation")
		fmt.Println("  hdl-gen.ts      - HDL code generation")
		fmt.Println("  circuit-analyze.ts - Circuit analysis")
		fmt.Println("  impedance.ts    - Impedance calculation")
		fmt.Println("  power-budget.ts - Power budget analysis")
		fmt.Println("  thermal.ts      - Thermal analysis")
		fmt.Println("  emc-check.ts    - EMC pre-check")
		fmt.Println("  dft-check.ts    - DFT analysis")
		fmt.Println("  smt-check.ts    - SMT assembly check")
		return
	}

	script := args[0]
	scriptPath := filepath.Join("ts-algorithms", script)
	if _, err := os.Stat(scriptPath); os.IsNotExist(err) {
		fmt.Fprintf(os.Stderr, "script not found: %s\n", scriptPath)
		os.Exit(2)
	}

	// Try ts-node
	if tsn, err := exec.LookPath("ts-node"); err == nil {
		cmd := exec.Command(tsn, scriptPath)
		cmd.Stdout = os.Stdout
		cmd.Stderr = os.Stderr
		if err := cmd.Run(); err != nil {
			fmt.Fprintf(os.Stderr, "ts-node error: %v\n", err)
			os.Exit(1)
		}
		return
	}

	// Try deno
	if deno, err := exec.LookPath("deno"); err == nil {
		cmdArgs := []string{"run", scriptPath}
		cmdArgs = append(cmdArgs, args[1:]...)
		cmd := exec.Command(deno, cmdArgs...)
		cmd.Stdout = os.Stdout
		cmd.Stderr = os.Stderr
		if err := cmd.Run(); err != nil {
			fmt.Fprintf(os.Stderr, "deno error: %v\n", err)
			os.Exit(1)
		}
		return
	}

	// Try npx tsx
	if npx, err := exec.LookPath("npx"); err == nil {
		cmdArgs := []string{"tsx", scriptPath}
		cmdArgs = append(cmdArgs, args[1:]...)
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
