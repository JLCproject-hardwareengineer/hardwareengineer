// Thermal Analysis: junction temperature and thermal resistance.
interface ThermalData { power_mW: number; ta_c: number; rth_c_w: number; }
function thermal(data: ThermalData): { tj_c: number; margin_c: number; status: string } {
  const tj = data.ta_c + data.power_mW / 1000 * data.rth_c_w;
  const tjMax = 125;
  return {
    tj_c: Math.round(tj * 10) / 10,
    margin_c: Math.round((tjMax - tj) * 10) / 10,
    status: tj < tjMax ? "PASS" : "FAIL",
  };
}
const args = process.argv.slice(2);
if (args.length >= 3) {
  const data = { power_mW: parseFloat(args[0]), ta_c: parseFloat(args[1]), rth_c_w: parseFloat(args[2]) };
  console.log(JSON.stringify(thermal(data), null, 2));
} else {
  console.log("Thermal Analyzer (TypeScript)");
  console.log("Usage: hardwareengineer ts-algorithms thermal.ts 500 25 50");
}
