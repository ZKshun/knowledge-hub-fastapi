"use strict";
// Evidence setup only: fixed original ioredis, loopback, two expressly owned pipeline DBs.
const path = require("node:path");
const [exported, databaseText, owner, action] = process.argv.slice(2);
const names = {5: "knowledge_hub_legacy_v9_pipeline_r003", 6: "knowledge_hub_legacy_v9_pipeline_no_review_r002"};
const database = Number(databaseText);
if (names[database] !== owner || !["initialize", "verify"].includes(action)) throw new Error("Unexpected owned Redis scope");
const Redis = require(path.join(exported, "node_modules/ioredis"));
(async () => {
  const client = new Redis({host: "127.0.0.1", port: 56380, db: database, lazyConnect: true, retryStrategy: null, maxRetriesPerRequest: 0});
  try {
    await client.connect();
    const current = await client.get("_v9_pipeline_owner");
    if (current === owner) return;
    if (action !== "initialize" || current !== null || await client.dbsize() !== 0) throw new Error("Refusing unowned or nonempty Redis DB");
    if (await client.set("_v9_pipeline_owner", owner, "NX") !== "OK") throw new Error("Redis owner race");
  } finally { client.disconnect(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
