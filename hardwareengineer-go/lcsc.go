// LCSC component database: search and query.
package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

// LCSCSearchResult holds search results.
type LCSCSearchResult struct {
	OK     bool     `json:"ok"`
	Count  int      `json:"count"`
	Total  int      `json:"total"`
	Result []Product `json:"results"`
}

// loadLCSCDB loads the component database from JSON or returns embedded data.
var lcscProducts []Product

func init() {
	// Try loading from file
	for _, path := range []string{"lcsc-db.json", "../lcsc-db.json", "data/components_seed.json"} {
		if data, err := os.ReadFile(path); err == nil {
			var prods []Product
			if err := json.Unmarshal(data, &prods); err == nil {
				lcscProducts = prods
				return
			}
			// Try seed format
			var raw []map[string]interface{}
			if err := json.Unmarshal(data, &raw); err == nil {
				for _, r := range raw {
					lcscProducts = append(lcscProducts, Product{
						ProductCode:  getStr(r, "lcsc"),
						ProductModel: getStr(r, "mpn"),
						Description:  getStr(r, "description"),
						CategoryEn:   getStr(r, "category"),
						Package:      getStr(r, "package"),
					})
				}
				return
			}
		}
	}
	// Embedded fallback (key components)
	lcscProducts = []Product{
		{"C25804", "", "LM2596S-ADJ", "LM2596 adjustable buck converter, 3A", "regulator", "TO-263-5", 0, 0},
		{"C25805", "", "LM2596S-5.0", "LM2596 fixed 5V buck converter, 3A", "regulator", "TO-263-5", 0, 0},
		{"C20653", "", "AMS1117-3.3", "LDO 3.3V 1A", "regulator", "SOT-223", 0, 0},
		{"C20654", "", "AMS1117-5.0", "LDO 5V 1A", "regulator", "SOT-223", 0, 0},
		{"C73542", "", "MT3608CL6E", "Boost converter, 2A, 1.2MHz", "regulator", "SOT-23-6", 0, 0},
		{"C29882", "", "LM358DR", "Dual op-amp, low power", "opamp", "SOIC-8", 0, 0},
		{"C59033", "", "NE555DR", "NE555 precision timer", "timer", "SOIC-8", 0, 0},
		{"C77098", "", "CD4017BM96", "CMOS decade counter/divider", "logic", "SOIC-16", 0, 0},
		{"C112896", "", "SP3485CN", "RS-485 transceiver, 3.3V", "interface", "SOIC-8", 0, 0},
		{"C113035", "", "TJA1051T/3", "CAN transceiver, 3.3V", "interface", "SOIC-8", 0, 0},
		{"C113039", "", "SN65HVD230", "CAN transceiver, 3.3V (TI)", "interface", "SOIC-8", 0, 0},
		{"C3013946", "", "ESP32-S3-WROOM-1U-N16R8", "ESP32-S3 Wi-Fi/BLE module, 16 MB flash, 8 MB PSRAM", "mcu", "WIRELM-SMD", 0, 0},
		{"C2934562", "", "ESP32-C3-MINI-1-N4", "ESP32-C3 Wi-Fi/BLE module, 4 MB flash", "mcu", "SMD-53", 0, 0},
		{"C116386", "", "STM32F103C8T6", "ARM Cortex-M3 72 MHz 64 KB flash MCU", "mcu", "LQFP-48", 0, 0},
		{"C2040", "", "RP2040", "Dual Cortex-M0+ 133 MHz microcontroller", "mcu", "QFN-56", 0, 0},
		{"C8678", "", "SS34", "40 V 3 A Schottky rectifier diode", "diode", "SMA", 0, 0},
		{"C1525", "", "CL05B104KO5NNNC", "100 nF ceramic capacitor, 0402", "capacitor", "0402", 0, 0},
		{"C52923", "", "CL05A105KA5NQNC", "1 uF ceramic capacitor, 0402", "capacitor", "0402", 0, 0},
		{"C440198", "", "GRM21BR61H106KE43L", "10 uF ceramic capacitor, 0805", "capacitor", "0805", 0, 0},
		{"C25744", "", "0402WGF1002TCE", "10 kOhm resistor, 0402", "resistor", "0402", 0, 0},
		{"C11702", "", "0402WGF1001TCE", "1 kOhm resistor, 0402", "resistor", "0402", 0, 0},
		{"C165948", "", "TYPE-C-31-M-12", "USB Type-C receptacle", "connector", "USB-C_SMD", 0, 0},
		{"C3288646", "", "ICM-42670-P", "6-axis IMU: accelerometer and gyroscope", "sensor", "LGA-14", 0, 0},
		{"C5362283", "", "BMP581", "Barometric pressure sensor", "sensor", "LGA-10", 0, 0},
		{"C74752", "", "MP1584EN-LF-Z", "3 A 1.5 MHz step-down converter", "regulator", "SOIC-8", 0, 0},
		{"C479074", "", "SY8089A1AAC", "Step-down DC-DC converter", "regulator", "TSOT-23-5", 0, 0},
		{"C279948", "", "SWPA4030S2R2NT", "2.2 uH power inductor, 4030", "inductor", "IND-SMD", 0, 0},
		{"C153721", "", "ESD5311N-2/TR", "ESD protection diode", "protection", "DFN1006-2", 0, 0},
		{"C2296", "", "KT-0805Y", "Yellow LED, 0805", "led", "0805", 0, 0},
	}
}

func lcscSearch(keyword, category string, limit int) LCSCSearchResult {
	kw := strings.ToLower(strings.TrimSpace(keyword))
	var results []Product
	for _, p := range lcscProducts {
		if kw != "" {
			text := strings.ToLower(p.ProductCode + " " + p.ProductModel + " " + p.Description)
			if !strings.Contains(text, kw) {
				continue
			}
		}
		if category != "" && !strings.Contains(strings.ToLower(p.CategoryEn), strings.ToLower(category)) {
			continue
		}
		results = append(results, p)
		if len(results) >= limit {
			break
		}
	}
	return LCSCSearchResult{
		OK:     true,
		Count:  len(results),
		Total:  len(lcscProducts),
		Result: results,
	}
}

func lcscGet(code string) map[string]interface{} {
	for _, p := range lcscProducts {
		if strings.EqualFold(p.ProductCode, code) {
			return map[string]interface{}{"ok": true, "product": p}
		}
	}
	return map[string]interface{}{"ok": false, "error": "component " + code + " not found"}
}

func lcscStatus() map[string]interface{} {
	cats := map[string]int{}
	for _, p := range lcscProducts {
		cats[p.CategoryEn]++
	}
	type kv struct {
		Key string
		Val int
	}
	var sorted []kv
	for k, v := range cats {
		sorted = append(sorted, kv{k, v})
	}
	sort.Slice(sorted, func(i, j int) bool { return sorted[i].Val > sorted[j].Val })
	return map[string]interface{}{
		"ok":       true,
		"total":    len(lcscProducts),
		"categories": cats,
	}
}

func getStr(m map[string]interface{}, key string) string {
	if v, ok := m[key]; ok {
		if s, ok := v.(string); ok {
			return s
		}
	}
	return ""
}

var _ = filepath.Join
