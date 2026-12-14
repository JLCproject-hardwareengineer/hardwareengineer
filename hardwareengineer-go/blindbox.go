// Blind box: random module combination from 4 pools.
package main

import (
	"math/rand"
	"time"
)

// BlindBoxResult holds blind box output.
type BlindBoxResult struct {
	OK          bool              `json:"ok"`
	Combination map[string]string `json:"combination"`
	Circuit     Circuit          `json:"circuit"`
}

var blindBoxPools = map[string][]string{
	"power":   {"usb_c_5v", "dc_12v_jack", "battery_18650", "boost_3v7_to_5v"},
	"control": {"ne555_timer", "stm32_minimal", "esp8266", "lm358_opamp", "cd4017_counter"},
	"output":  {"relay_control", "dc_motor_hbridge", "buzzer_alarm", "oled_display", "rgb_led_array"},
	"sensor":  {"ldr_divider", "dht11_temp_humidity", "push_button", "potentiometer", "mic_sensor"},
}

func runBlindBox(seed int) BlindBoxResult {
	rng := rand.New(rand.NewSource(int64(seed)))
	comb := map[string]string{
		"power":   blindBoxPools["power"][rng.Intn(len(blindBoxPools["power"]))],
		"control": blindBoxPools["control"][rng.Intn(len(blindBoxPools["control"]))],
		"output":  blindBoxPools["output"][rng.Intn(len(blindBoxPools["output"]))],
		"sensor":  blindBoxPools["sensor"][rng.Intn(len(blindBoxPools["sensor"]))],
	}

	// Generate a circuit based on the combination
	name := "led" // default
	if c, ok := comb["control"]; ok {
		switch c {
		case "ne555_timer":
			name = "timer555"
		case "esp8266":
			name = "led"
		case "cd4017_counter":
			name = "led"
		case "lm358_opamp":
			name = "opamp_buffer"
		}
	}

	circuit, ok := getCircuit(name)
	if !ok {
		circuit = Circuit{Name: "led", OK: true,
			Modules: map[string]Module{
				"R1": r(map[string]string{"1": "/VCC", "2": "/LED_A"}),
				"D1": m("LED", "RED", map[string]string{"A": "/LED_A", "K": "/GND"}),
			},
			Netlist: net("/VCC", "R1.1", "/LED_A", "R1.2,D1.A", "/GND", "D1.K"),
		}
	}

	return BlindBoxResult{
		OK:          true,
		Combination: comb,
		Circuit:     circuit,
	}
}

var _ = time.Now
