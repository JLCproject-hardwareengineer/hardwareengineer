// File operations: read, write, list, search, diff.
package main

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

// FileOpResult holds file operation results.
type FileOpResult struct {
	OK      bool   `json:"ok"`
	Path    string `json:"path"`
	Content string `json:"content,omitempty"`
	Lines   int    `json:"lines,omitempty"`
	Matches []string `json:"matches,omitempty"`
	Error   string `json:"error,omitempty"`
}

func fileRead(path string) FileOpResult {
	data, err := os.ReadFile(path)
	if err != nil {
		return FileOpResult{OK: false, Error: err.Error()}
	}
	return FileOpResult{
		OK: true, Path: path, Content: string(data),
		Lines: strings.Count(string(data), "\n") + 1,
	}
}

func fileWrite(path, content string) FileOpResult {
	dir := filepath.Dir(path)
	os.MkdirAll(dir, 0755)
	if err := os.WriteFile(path, []byte(content), 0644); err != nil {
		return FileOpResult{OK: false, Error: err.Error()}
	}
	return FileOpResult{OK: true, Path: path, Lines: strings.Count(content, "\n") + 1}
}

func fileList(dir string, pattern string) FileOpResult {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return FileOpResult{OK: false, Error: err.Error()}
	}
	var matches []string
	for _, e := range entries {
		if pattern == "" || strings.Contains(e.Name(), pattern) {
			info, _ := e.Info()
			matches = append(matches, fmt.Sprintf("%s\t%d\t%s", e.Name(), info.Size(),
				func() string {
					if e.IsDir() {
						return "dir"
					}
					return "file"
				}()))
		}
	}
	return FileOpResult{OK: true, Matches: matches}
}

func fileSearch(dir, query string) FileOpResult {
	var results []string
	filepath.Walk(dir, func(path string, info os.FileInfo, err error) error {
		if err != nil {
			return nil
		}
		if !info.IsDir() && strings.Contains(path, query) {
			results = append(results, path)
		}
		return nil
	})
	return FileOpResult{OK: true, Matches: results}
}

func fileDiff(oldPath, newPath string) FileOpResult {
	oldData, _ := os.ReadFile(oldPath)
	newData, _ := os.ReadFile(newPath)
	oldLines := strings.Split(string(oldData), "\n")
	newLines := strings.Split(string(newData), "\n")
	var diff []string
	oi, ni := 0, 0
	for oi < len(oldLines) || ni < len(newLines) {
		if oi < len(oldLines) && (ni >= len(newLines) || oldLines[oi] != newLines[ni]) {
			diff = append(diff, fmt.Sprintf("-%s", oldLines[oi]))
			oi++
		} else if ni < len(newLines) && (oi >= len(oldLines) || oldLines[oi] != newLines[ni]) {
			diff = append(diff, fmt.Sprintf("+%s", newLines[ni]))
			ni++
		} else {
			oi++
			ni++
		}
	}
	return FileOpResult{OK: true, Matches: diff}
}
