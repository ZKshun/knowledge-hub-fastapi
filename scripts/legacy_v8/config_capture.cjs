"use strict";
// Observe fixed compiled factories with SDK constructors replaced only at I/O boundaries.
const fs = require("node:fs");
const path = require("node:path");
const {sourceInfo, artifacts, tag, sha} = require("./infra_source.cjs");
async function main() {
  const [exported, manifest, output] = process.argv.slice(2);
  const source = sourceInfo(exported, manifest);
  const req = source.req;
  const {ConfigService} = req("@nestjs/config");
  source.provenance.dependencies.config = {
    version: req("@nestjs/config/package.json").version,
    packageSha256: sha(fs.readFileSync(req.resolve("@nestjs/config/package.json"))),
    serviceSha256: sha(fs.readFileSync(req.resolve("@nestjs/config/dist/config.service.js")))
  };
  const {MailerModule} = req("@nestjs-modules/mailer");
  const originalFactory = MailerModule.forRootAsync;
  let mailFactory;
  MailerModule.forRootAsync = function(options) {
    mailFactory = options.useFactory;
    return originalFactory.call(this, options);
  };
  const redisPath = req.resolve("ioredis");
  req("ioredis");
  const originalRedis = require.cache[redisPath].exports;
  const redisOptions = [];
  require.cache[redisPath].exports = class CaptureRedis {
    constructor(options) { redisOptions.push(options); }
  };
  let RedisService, AuthService;
  try {
    RedisService = req("./dist/redis/redis.service.js").RedisService;
    AuthService = req("./dist/auth/auth.service.js").AuthService;
    req("./dist/app.module.js");
  } finally {
    MailerModule.forRootAsync = originalFactory;
    require.cache[redisPath].exports = originalRedis;
  }
  if (typeof mailFactory !== "function") throw new Error("Original mail factory not captured");
  const keys = ["REQUIRE_EMAIL_VERIFICATION", "APP_PUBLIC_URL", "MAIL_HOST", "MAIL_PORT", "MAIL_SECURE", "MAIL_USER", "MAIL_PASS", "MAIL_FROM", "REDIS_HOST", "REDIS_PORT", "REDIS_PASSWORD", "REDIS_DB"];
  const values = [undefined, null, "", " ", "true", "false", true, false, 0, 1, "6379", "bad", [], ["2"], {}, "Synthetic 中文"];
  const observations = [];
  for (const key of keys) for (const [index,value] of values.entries()) {
    const config = new ConfigService({[key]: value});
    config.skipProcessEnv = true;
    new RedisService(config);
    const auth = new AuthService({}, {}, config, {}, {}, {});
    observations.push({name: key + "-" + index, key, input: tag(value),
      mail: tag(mailFactory(config)), redis: tag(redisOptions.pop()),
      requireEmailVerification: auth.requireEmailVerification(),
      publicUrl: tag(config.get("APP_PUBLIC_URL", "http://localhost:3000"))});
  }
  fs.mkdirSync(output, {recursive:false});
  artifacts(output, observations, source,
    [__filename, path.join(__dirname,"config_capture.py"), path.join(__dirname,"infra_source.cjs"), path.join(__dirname,"launch.py")],
    "Original compiled AppModule mail factory, RedisService constructor, AuthService flag with real ConfigService internal raw values; skipProcessEnv=true; intercepted Redis constructor only, no real SMTP/Redis/PG connection claim.");
}
main().catch(error => { console.error(error); process.exitCode=1; });
