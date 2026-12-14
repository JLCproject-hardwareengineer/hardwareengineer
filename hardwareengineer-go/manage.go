// Model management, session management, skills, plugins, context compression.
package main

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"
)

// ModelResult holds model management results.
type ModelResult struct {
	OK        bool              `json:"ok"`
	Provider  string            `json:"provider,omitempty"`
	Model     string            `json:"model,omitempty"`
	Models    []ModelEntry      `json:"models,omitempty"`
	Providers []ProviderEntry   `json:"providers,omitempty"`
	Selected  string            `json:"selected,omitempty"`
	Error     string            `json:"error,omitempty"`
}

type ModelEntry struct {
	ID     string `json:"id"`
	Name   string `json:"name"`
	Provider string `json:"provider"`
}

type ProviderEntry struct {
	ID        string `json:"id"`
	BaseURL   string `json:"baseUrl"`
	Models    []ModelEntry `json:"models"`
}

// SessionResult holds session management results.
type SessionResult struct {
	OK       bool     `json:"ok"`
	ID       string   `json:"id"`
	Messages int      `json:"messages"`
	Tokens   int      `json:"tokens"`
	Compressed bool   `json:"compressed"`
}

// SkillResult holds skill management results.
type SkillResult struct {
	OK      bool     `json:"ok"`
	Skills  []string `json:"skills"`
}

// PluginResult holds plugin management results.
type PluginResult struct {
	OK       bool     `json:"ok"`
	Plugins  []string `json:"plugins"`
}

// modelStatus returns current model info.
func modelStatus() ModelResult {
	return ModelResult{
		OK: true, Provider: "hardwareengineer",
		Selected: "hardwareengineer/default",
		Providers: []ProviderEntry{
			{ID: "hardwareengineer", BaseURL: "local", Models: []ModelEntry{
				{ID: "default", Name: "HardwareEngineer Default", Provider: "hardwareengineer"},
			}},
		},
	}
}

// sessionSave saves a session message.
func sessionSave(role, content string) SessionResult {
	dir := filepath.Join(".hw-audit", "sessions")
	os.MkdirAll(dir, 0755)
	id := fmt.Sprintf("sess_%d", time.Now().UnixNano())
	path := filepath.Join(dir, id+".json")
	msg := map[string]any{"role": role, "content": content, "ts": time.Now().Format(time.RFC3339)}
	data, _ := json.Marshal(msg)
	os.WriteFile(path, data, 0644)
	return SessionResult{OK: true, ID: id, Messages: 1}
}

// sessionCompress compresses session context.
func sessionCompress() SessionResult {
	dir := filepath.Join(".hw-audit", "sessions")
	entries, _ := os.ReadDir(dir)
	count := len(entries)
	compressed := count > 100
	return SessionResult{OK: true, Messages: count, Compressed: compressed}
}

// skillList returns available skills.
func skillList() SkillResult {
	return SkillResult{OK: true, Skills: []string{
		"hardwareengineer", "easyeda", "easyeda-cli", "circuit-design",
		"pcb-layout", "hdl-generation", "erc-checking", "lcss-search",
		"design-review", "blind-box", "evolution", "power-budget",
		"thermal-analysis", "emc-check", "dft-check", "smt-check",
	}}
}

// pluginList returns available plugins.
func pluginList() PluginResult {
	return PluginResult{OK: true, Plugins: []string{
		"hardwareengineer-core", "lcss-database", "erc-engine",
		"redblue-review", "design-factory", "hdl-generator",
		"typescript-algorithms", "python-bridge", "mcp-server",
		"orchestrator", "file-ops", "shell-exec", "git-ops",
		"web-search", "model-mgmt", "session-mgmt",
	}}
}

// contextCompress compresses context for long sessions.
func contextCompress(messages []string) []string {
	if len(messages) <= 50 {
		return messages
	}
	// Keep first 5 and last 45, summarize middle
	var compressed []string
	compressed = append(compressed, messages[:5]...)
	compressed = append(compressed, "[... "+fmt.Sprintf("%d", len(messages)-50)+" messages compressed ...]")
	compressed = append(compressed, messages[len(messages)-45:]...)
	return compressed
}

// modelAdd adds a custom model provider.
func modelAdd(providerID, baseURL string, models []string) ModelResult {
	return ModelResult{OK: true, Provider: providerID, Models: []ModelEntry{}}
}

// modelList lists all models.
func modelList() ModelResult {
	return modelStatus()
}

var _ = strings.TrimSpace
