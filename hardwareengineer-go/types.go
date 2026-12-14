// Package main - HardwareEngineer Go CLI types.
package main

import "strings"

// Product represents an LCSC component.
type Product struct {
	ProductCode  string  `json:"productCode"`
	BrandNameEn  string  `json:"brandNameEn"`
	ProductModel string  `json:"productModel"`
	Description  string  `json:"description"`
	CategoryEn   string  `json:"categoryEn"`
	Package      string  `json:"package"`
	Stock        int     `json:"stock"`
	UnitPrice    float64 `json:"unitPrice"`
}

// Module is a component in a circuit.
type Module struct {
	Kind    string            `json:"kind"`
	Value   string            `json:"value"`
	Package string            `json:"package"`
	Lcsc    string            `json:"lcsc"`
	Pins    map[string]string `json:"pins"`
}

// Netlist is the golden source for a circuit.
type Netlist struct {
	Connections []Connection `json:"connections"`
}

// Connection links a net to its points.
type Connection struct {
	Net    string   `json:"net"`
	Points []string `json:"points"`
}

// Circuit is a complete design.
type Circuit struct {
	OK      bool              `json:"ok"`
	Modules map[string]Module `json:"modules"`
	Netlist Netlist           `json:"netlist"`
	Name    string            `json:"name"`
}

func m(kind, value string, pins map[string]string) Module {
	return Module{Kind: kind, Value: value, Package: "0603", Pins: pins}
}

func r(pins map[string]string) Module { return m("RES", "", pins) }
func c(pins map[string]string) Module { return m("CAP", "", pins) }
func d(pins map[string]string) Module { return m("DIODE", "", pins) }

func net(pairs ...string) Netlist {
	var connections []Connection
	for i := 0; i+1 < len(pairs); i += 2 {
		points := strings.Split(pairs[i+1], ",")
		connections = append(connections, Connection{Net: pairs[i], Points: points})
	}
	return Netlist{Connections: connections}
}
