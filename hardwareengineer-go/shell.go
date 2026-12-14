// Shell execution, git operations, web search bridge.
package main

import (
	"fmt"
	"os/exec"
	"runtime"
	"strings"
	"time"
)

// ShellResult holds shell execution results.
type ShellResult struct {
	OK      bool   `json:"ok"`
	Command string `json:"command"`
	Stdout  string `json:"stdout"`
	Stderr  string `json:"stderr"`
	ExitCode int  `json:"exitCode"`
	DurationMs int64 `json:"durationMs"`
}

func shellExec(command string) ShellResult {
	if runtime.GOOS == "windows" {
		command = "cmd /C " + command
	}
	start := time.Now()
	cmd := exec.Command("sh", "-c", command)
	if runtime.GOOS == "windows" {
		cmd = exec.Command("cmd", "/C", command)
	}
	var stdout, stderr strings.Builder
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	err := cmd.Run()
	duration := time.Since(start).Milliseconds()
	exitCode := 0
	if err != nil {
		if exitErr, ok := err.(*exec.ExitError); ok {
			exitCode = exitErr.ExitCode()
		} else {
			exitCode = -1
		}
	}
	return ShellResult{
		OK: exitCode == 0, Command: command,
		Stdout: stdout.String(), Stderr: stderr.String(),
		ExitCode: exitCode, DurationMs: duration,
	}
}

// GitResult holds git operation results.
type GitResult struct {
	OK      bool     `json:"ok"`
	Output  string   `json:"output"`
	Files   []string `json:"files,omitempty"`
	Error   string   `json:"error,omitempty"`
}

func gitOp(args string) GitResult {
	cmd := exec.Command("git", strings.Fields(args)...)
	var stdout strings.Builder
	cmd.Stdout = &stdout
	cmd.Stderr = &stdout
	err := cmd.Run()
	if err != nil {
		return GitResult{OK: false, Error: err.Error()}
	}
	return GitResult{OK: true, Output: stdout.String()}
}

func gitStatus() GitResult {
	return gitOp("status --short")
}

func gitDiff() GitResult {
	return gitOp("diff --stat")
}

func gitLog(n int) GitResult {
	return gitOp(fmt.Sprintf("log --oneline -%d", n))
}

// WebResult holds web search results.
type WebResult struct {
	OK     bool     `json:"ok"`
	Query  string   `json:"query"`
	Results []WebResultItem `json:"results"`
	Error  string   `json:"error,omitempty"`
}

type WebResultItem struct {
	Title   string `json:"title"`
	URL     string `json:"url"`
	Snippet string `json:"snippet"`
}

// webSearch uses external search tool or returns cached knowledge.
func webSearch(query string) WebResult {
	// Try curl to a search API
	cmd := exec.Command("curl", "-s", "-m", "10",
		"https://api.duckduckgo.com/?q="+query+"&format=json")
	var stdout strings.Builder
	cmd.Stdout = &stdout
	err := cmd.Run()
	if err != nil {
		return WebResult{OK: false, Query: query, Error: "search unavailable: " + err.Error()}
	}
	return WebResult{OK: true, Query: query, Results: []WebResultItem{
		{Title: query, URL: "https://duckduckgo.com/?q=" + query, Snippet: stdout.String()[:min(200, stdout.Len())]},
	}}
}

func min(a, b int) int {
	if a < b {
		return a
	}
	return b
}
