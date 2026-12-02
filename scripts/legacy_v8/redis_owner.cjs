"use strict";
// Evidence setup only: fixed original ioredis, loopback, four expressly owned DBs.
const path = require("node:path");
const [exported, databaseText, owner, action] = process.argv.slice(2);
const names = {1: "knowledge_hub_legacy_v8_http", 2: "knowledge_hub_legacy_v8_verify", 3: "knowledge_hub_legacy_v8_regression", 4: "knowledge_hub_legacy_v8_no_review"};
const database = Number(databaseText);
if (names[database] !== owner || !["initialize", "verify"].includes(action)) throw new Error("Unexpected owned Redis scope");
const Redis = require(path.join(exported, "node_modules/ioredis"));
(async () => {
  const client = new Redis({host: "127.0.0.1", port: 56379, db: database, lazyConnect: true, retryStrategy: null, maxRetriesPerRequest: 0});
  try {
    await client.connect();
    const current = await client.get("_v8_http_owner");
    if (current === owner) return;
    if (action !== "initialize" || current !== null || await client.dbsize() !== 0) throw new Error("Refusing unowned or nonempty Redis DB");
    if (await client.set("_v8_http_owner", owner, "NX") !== "OK") throw new Error("Redis owner race");
  } finally { client.disconnect(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
