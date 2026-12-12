/**
 * ArcheoScope Origins - Coordinate Scan CLI (Bun)
 *
 * Calls POST /api/scientific/analyze on the local FastAPI backend.
 *
 * Usage:
 *   bun run scan -- --lat 29.9792 --lon 31.1342 --name "Giza Plateau" --delta 0.005
 */

interface ScanArgs {
  lat: number;
  lon: number;
  delta: number;
  name: string;
  apiUrl: string;
}

function parseArgs(argv: string[]): ScanArgs {
  const args: ScanArgs = {
    lat: 29.9792,
    lon: 31.1342,
    delta: 0.005,
    name: "Giza Plateau",
    apiUrl: process.env.ARCHEOSCOPE_API_URL || "http://127.0.0.1:8003",
  };

  for (let i = 0; i < argv.length; i++) {
    const flag = argv[i];
    const next = argv[i + 1];
    if (flag === "--lat" && next) {
      args.lat = Number(next);
      i++;
    } else if (flag === "--lon" && next) {
      args.lon = Number(next);
      i++;
    } else if (flag === "--delta" && next) {
      args.delta = Number(next);
      i++;
    } else if (flag === "--name" && next) {
      args.name = next;
      i++;
    } else if (flag === "--api" && next) {
      args.apiUrl = next.replace(/\/$/, "");
      i++;
    }
  }

  if (Number.isNaN(args.lat) || Number.isNaN(args.lon) || Number.isNaN(args.delta)) {
    throw new Error("Invalid numeric coordinates. Use --lat <num> --lon <num> --delta <deg>.");
  }

  return args;
}

async function main() {
  const opts = parseArgs(Bun.argv.slice(2));
  const payload = {
    lat_min: Number((opts.lat - opts.delta).toFixed(6)),
    lat_max: Number((opts.lat + opts.delta).toFixed(6)),
    lon_min: Number((opts.lon - opts.delta).toFixed(6)),
    lon_max: Number((opts.lon + opts.delta).toFixed(6)),
    region_name: opts.name,
  };

  console.log(`[scan] POST ${opts.apiUrl}/api/scientific/analyze`);
  console.log("[scan] Payload:", JSON.stringify(payload));

  const t0 = performance.now();
  const res = await fetch(`${opts.apiUrl}/api/scientific/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const elapsedSec = ((performance.now() - t0) / 1000).toFixed(1);

  if (!res.ok) {
    console.error(`[scan] HTTP ${res.status} (${elapsedSec}s):`, await res.text());
    process.exit(1);
  }

  const data = (await res.json()) as Record<string, unknown>;
  const sci = (data.scientific_output ?? {}) as Record<string, unknown>;
  const cls = (data.official_classification ?? {}) as Record<string, unknown>;
  const map = (data.anomaly_map ?? {}) as Record<string, unknown>;

  console.log(`\n[scan] HTTP 200 OK in ${elapsedSec}s`);
  console.log("  analysis_id:", data.analysis_id);
  console.log("  veredicto:", cls.veredicto);
  console.log("  territorial_coherence_score:", data.territorial_coherence_score);
  console.log("  scientific_rigor_score:", data.scientific_rigor_score);
  console.log("  instruments_measured:", sci.instruments_measured);
  console.log("  available_instruments:", sci.available_instruments);
  console.log("  anomaly_map:", map.visualization_url ?? map.path ?? "none");
}

await main();
