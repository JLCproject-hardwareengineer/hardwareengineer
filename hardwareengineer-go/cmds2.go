// Command handlers for dispatch, loop, file, shell, git, web, model, session, skill, plugin, context.
package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"
)

func cmdDispatch(args []string) {
	fs := flag.NewFlagSet("dispatch", flag.ExitOnError)
	parallel := fs.Bool("parallel", false, "run agents in parallel")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	result := runDispatch(*parallel)
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("DAG: %d tasks, %d agents\n", len(result.Tasks), len(result.Agents))
		for _, id := range result.Order {
			fmt.Printf("  %s\n", id)
		}
	}
}

func cmdLoop(args []string) {
	fs := flag.NewFlagSet("loop", flag.ExitOnError)
	name := fs.String("name", "led", "circuit name")
	retries := fs.Int("retries", 5, "max retries")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	result := runLoop(*name, *retries)
	if *jsonOut {
		 output(result)
	} else {
		fmt.Printf("Loop: ok=%v attempts=%v\n", result["ok"], result["attempts"])
		fmt.Printf("  %s\n", result["message"])
	}
}

func cmdFile(args []string) {
	fs := flag.NewFlagSet("file", flag.ExitOnError)
	op := fs.String("op", "read", "read, write, list, search, diff")
	path := fs.String("path", "", "file path")
	content := fs.String("content", "", "content for write")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	var result FileOpResult
	switch *op {
	case "read":
		result = fileRead(*path)
	case "write":
		result = fileWrite(*path, *content)
	case "list":
		result = fileList(*path, "")
	case "search":
		result = fileSearch(*path, *content)
	case "diff":
		result = fileDiff(*path, *content)
	default:
		result = FileOpResult{OK: false, Error: "unknown op: " + *op}
	}
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("File %s: ok=%v\n", *op, result.OK)
		if result.Content != "" {
			fmt.Println(result.Content)
		}
	}
}

func cmdShell(args []string) {
	fs := flag.NewFlagSet("shell", flag.ExitOnError)
	command := fs.String("command", "", "shell command")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	result := shellExec(*command)
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Shell: ok=%v exit=%d\n", result.OK, result.ExitCode)
		fmt.Println(result.Stdout)
		if result.Stderr != "" {
			fmt.Fprintln(os.Stderr, result.Stderr)
		}
	}
}

func cmdGit(args []string) {
	fs := flag.NewFlagSet("git", flag.ExitOnError)
	op := fs.String("op", "status", "status, diff, log")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	var result GitResult
	switch *op {
	case "status":
		result = gitStatus()
	case "diff":
		result = gitDiff()
	case "log":
		result = gitLog(10)
	default:
		result = GitResult{OK: false, Error: "unknown op: " + *op}
	}
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Git %s: ok=%v\n", *op, result.OK)
		fmt.Println(result.Output)
	}
}

func cmdWeb(args []string) {
	fs := flag.NewFlagSet("web", flag.ExitOnError)
	query := fs.String("query", "", "search query")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	result := webSearch(*query)
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Web: ok=%v query=%s\n", result.OK, result.Query)
		for _, r := range result.Results {
			fmt.Printf("  %s: %s\n", r.Title, r.URL)
		}
	}
}

func cmdModel(args []string) {
	fs := flag.NewFlagSet("model", flag.ExitOnError)
	op := fs.String("op", "status", "status, list, add")
	provider := fs.String("provider", "", "provider ID")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	var result ModelResult
	switch *op {
	case "status":
		result = modelStatus()
	case "list":
		result = modelList()
	case "add":
		result = modelAdd(*provider, "", nil)
	default:
		result = ModelResult{OK: false, Error: "unknown op: " + *op}
	}
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Model: ok=%v provider=%s\n", result.OK, result.Provider)
	}
}

func cmdSession(args []string) {
	fs := flag.NewFlagSet("session", flag.ExitOnError)
	op := fs.String("op", "list", "save, compress, list")
	role := fs.String("role", "user", "message role")
	content := fs.String("content", "", "message content")
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	var result SessionResult
	switch *op {
	case "save":
		result = sessionSave(*role, *content)
	case "compress":
		result = sessionCompress()
	default:
		result = SessionResult{OK: true, Messages: 0}
	}
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Session: ok=%v messages=%d\n", result.OK, result.Messages)
	}
}

func cmdSkill(args []string) {
	fs := flag.NewFlagSet("skill", flag.ExitOnError)
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	result := skillList()
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Skills (%d):\n", len(result.Skills))
		for _, s := range result.Skills {
			fmt.Printf("  %s\n", s)
		}
	}
}

func cmdPlugin(args []string) {
	fs := flag.NewFlagSet("plugin", flag.ExitOnError)
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	result := pluginList()
	if *jsonOut {
		output(result)
	} else {
		fmt.Printf("Plugins (%d):\n", len(result.Plugins))
		for _, p := range result.Plugins {
			fmt.Printf("  %s\n", p)
		}
	}
}

func cmdContext(args []string) {
	fs := flag.NewFlagSet("context", flag.ExitOnError)
	jsonOut := fs.Bool("json", false, "output JSON")
	fs.Parse(args)

	msgs := []string{
		"system: You are HardwareEngineer, a hardware design agent.",
		"user: Design a LM2596 buck converter",
		"assistant: Generating circuit...",
		"user: Check ERC",
		"assistant: ERC passed",
	}
	compressed := contextCompress(msgs)
	if *jsonOut {
		output(map[string]any{"ok": true, "original": len(msgs), "compressed": len(compressed)})
	} else {
		fmt.Printf("Context: %d -> %d messages\n", len(msgs), len(compressed))
	}
}

var _ = json.Marshal
