// ERC Checker: static netlist validation for shorts, floating pins, GND.
// TypeScript algorithm - run with: hardwareengineer ts-algorithms erc-check.ts

interface Module {
  kind: string;
  value: string;
  pins: Record<string, string>;
}

interface Connection {
  net: string;
  points: string[];
}

interface Netlist {
  connections: Connection[];
}

interface Circuit {
  ok: boolean;
  modules: Record<string, Module>;
  netlist: Netlist;
  name: string;
}

interface ERCCheckResult {
  ok: boolean;
  errors: string[];
  warnings: string[];
  checks: Record<string, number>;
}

function ercCheck(circuit: Circuit): ERCCheckResult {
  const errors: string[] = [];
  const warnings: string[] = [];
  const powerInputs = new Set(["GND", "VCC", "VIN", "VOUT", "/GND", "/VCC", "/VIN", "/VOUT", "5V", "3V3", "/5V", "/3V3"]);

  const nets = new Map<string, string[]>();
  for (const conn of circuit.netlist.connections) {
    nets.set(conn.net, conn.points);
  }

  // Check 1: floating nets
  for (const [net, points] of nets) {
    if (points.length < 2 && !powerInputs.has(net)) {
      errors.push(`floating net: ${net} has only 1 point: ${points.join(",")}`);
    }
  }

  // Check 2: GND must exist
  let hasGND = false;
  for (const net of nets.keys()) {
    if (net.includes("GND")) {
      hasGND = true;
      break;
    }
  }
  if (!hasGND) {
    errors.push("no GND net defined");
  }

  // Check 3: short circuits
  const pinToNets = new Map<string, Set<string>>();
  for (const [net, points] of nets) {
    for (const p of points) {
      if (!pinToNets.has(p)) pinToNets.set(p, new Set());
      pinToNets.get(p)!.add(net);
    }
  }
  let shortCount = 0;
  for (const [pin, netSet] of pinToNets) {
    if (netSet.size > 1) {
      errors.push(`short circuit: ${pin} on multiple nets`);
      shortCount++;
    }
  }

  // Check 4: decoupling (IC power pins need 0.1uF)
  let icCount = 0;
  let capCount = 0;
  for (const mod of Object.values(circuit.modules)) {
    if (["IC", "LDO", "BUCK", "OPAMP", "TIMER", "COMP"].includes(mod.kind)) icCount++;
    if (mod.kind === "CAP") capCount++;
  }
  if (icCount > 0 && capCount < icCount) {
    warnings.push(`decoupling: ${icCount} ICs but only ${capCount} caps`);
  }

  return {
    ok: errors.length === 0,
    errors,
    warnings,
    checks: {
      floating_nets: errors.filter(e => e.includes("floating")).length,
      short_circuits: shortCount,
      missing_gnd: hasGND ? 0 : 1,
      total_errors: errors.length,
      total_warnings: warnings.length,
    },
  };
}

// CLI entry
const args = process.argv.slice(2);
if (args.length > 0 && args[0] === "--json") {
  // Read circuit from stdin
  let input = "";
  process.stdin.setEncoding("utf8");
  process.stdin.on("data", (chunk) => input += chunk);
  process.stdin.on("end", () => {
    const circuit: Circuit = JSON.parse(input);
    const result = ercCheck(circuit);
    console.log(JSON.stringify(result, null, 2));
  });
} else {
  console.log("ERC Checker (TypeScript)");
  console.log("Usage: echo '<circuit-json>' | hardwareengineer ts-algorithms erc-check.ts --json");
}
