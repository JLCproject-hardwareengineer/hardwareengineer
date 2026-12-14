// Reasoning: analyze requirements before generating circuits.
package main

import "strings"

// ReasonResult holds reasoning output.
type ReasonResult struct {
	Schema             string   `json:"schema"`
	Prompt             string   `json:"prompt"`
	DetectedSubsystems []string `json:"detectedSubsystems"`
	SuggestedBlocks    []string `json:"suggestedBlocks"`
	Constraints        []string `json:"constraints"`
	Missing            []string `json:"missing"`
	BlockCount         int      `json:"blockCount"`
}

func runReason(prompt string) ReasonResult {
	lower := strings.ToLower(prompt)
	var subsystems []string
	var blocks []string
	constraints := []string{
		"use official JLC library", "no custom symbols", "left-in right-out",
		"power-top ground-bottom", "ERC=0 DRC=0 before delivery",
	}

	if hasAny(lower, []string{"usb", "typec", "type-c", "供电", "电源"}) {
		subsystems = append(subsystems, "power_input")
		blocks = append(blocks, "usb_c_power")
	}
	if hasAny(lower, []string{"ldo", "3.3v", "3v3", "稳压", "线性"}) {
		subsystems = append(subsystems, "voltage_regulation")
		blocks = append(blocks, "power_ldo_3v3")
	}
	if hasAny(lower, []string{"按键", "button", "按钮", "key"}) {
		subsystems = append(subsystems, "input")
		blocks = append(blocks, "button")
	}
	if hasAny(lower, []string{"led", "灯", "指示灯"}) {
		subsystems = append(subsystems, "output")
		blocks = append(blocks, "led")
	}
	if hasAny(lower, []string{"i2c", "i²c", "传感器", "sensor"}) {
		subsystems = append(subsystems, "i2c_bus")
		blocks = append(blocks, "i2c_header")
	}
	if hasAny(lower, []string{"晶振", "crystal", "时钟"}) {
		subsystems = append(subsystems, "clock")
		blocks = append(blocks, "crystal_clock")
	}
	if hasAny(lower, []string{"rs485", "485", "modbus"}) {
		subsystems = append(subsystems, "industrial_bus")
		blocks = append(blocks, "rs485_transceiver")
	}
	if hasAny(lower, []string{"can", "can总线"}) {
		subsystems = append(subsystems, "can_bus")
		blocks = append(blocks, "can_transceiver")
	}
	if hasAny(lower, []string{"电池", "battery", "充电", "charger"}) {
		subsystems = append(subsystems, "battery")
		blocks = append(blocks, "battery_tp4056")
	}
	if hasAny(lower, []string{"音频", "audio", "codec", "喇叭", "speaker"}) {
		subsystems = append(subsystems, "audio")
	}
	if hasAny(lower, []string{"摄像头", "camera", "dvp"}) {
		subsystems = append(subsystems, "camera")
	}
	if hasAny(lower, []string{"imu", "六轴", "姿态"}) {
		subsystems = append(subsystems, "imu")
	}
	if hasAny(lower, []string{"sd", "存储", "tf"}) {
		subsystems = append(subsystems, "storage")
	}
	if hasAny(lower, []string{"烧录", "uart", "boot"}) {
		subsystems = append(subsystems, "programming")
	}
	if hasAny(lower, []string{"扩展", "expansion", "gh1.25"}) {
		subsystems = append(subsystems, "expansion")
	}

	if len(blocks) == 0 {
		missing := []string{"no blocks detected; provide more detail"}
		return ReasonResult{
			Schema: "hardwareengineer.reasoning/v1", Prompt: prompt,
			DetectedSubsystems: subsystems, SuggestedBlocks: blocks,
			Constraints: constraints, Missing: missing, BlockCount: 0,
		}
	}

	return ReasonResult{
		Schema: "hardwareengineer.reasoning/v1", Prompt: prompt,
		DetectedSubsystems: subsystems, SuggestedBlocks: blocks,
		Constraints: constraints, Missing: nil, BlockCount: len(blocks),
	}
}

func hasAny(s string, subs []string) bool {
	for _, sub := range subs {
		if strings.Contains(s, sub) {
			return true
		}
	}
	return false
}
