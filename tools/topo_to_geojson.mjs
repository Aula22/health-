// Converts world-atlas TopoJSON (Natural Earth) to GeoJSON. Usage: node topo_to_geojson.mjs <in.json> <out.json>
import { readFileSync, writeFileSync } from "node:fs";
import { feature } from "topojson-client";
const [input, output] = process.argv.slice(2);
const topology = JSON.parse(readFileSync(input, "utf8"));
writeFileSync(output, JSON.stringify(feature(topology, topology.objects.countries)));
