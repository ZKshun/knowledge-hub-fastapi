'use strict';
// Real original service/TypeORM/Mongoose. Publisher/parser/S3 are explicit controlled ports.
const fs = require('node:fs');
const path = require('node:path');
const { sourceInfo, tag, decode, writeArtifacts } = require('./actor_source.cjs');
const ID = '9007199254741037', REVIEW = '9007199254742037';
const CONTENT = '6b0e8a52ae01e5cdcb0dc037';
const ACTOR_ID = '9007199254741370', EXPLICIT = '9007199254741371', PRIOR = '9007199254741399';
const STAMP = '2025-01-02T03:04:05.678Z';
const UNDEFINED = { $js: 'undefined' };
const actor = { userId: ACTOR_ID, username: 'synthetic-actor', realName: null, roles: [] };

function recipes() {
  const rows = [], add = (name, operation, values = {}) => rows.push({
    name, operation, approval: true, ...values,
  });
  for (const [name, value] of [
    ['omitted', UNDEFINED], ['null', null], ['missing-user-id', { username: 'actor' }],
    ['null-user-id', { ...actor, userId: null }], ['empty-user-id', { ...actor, userId: '' }],
    ['numeric-zero-user-id', { ...actor, userId: 0 }], ['string-zero-user-id', { ...actor, userId: '0' }],
    ['fallback', actor],
  ]) add('create-' + name, 'create', { actor: value, omitActor: name === 'omitted' });
  for (const [name, dto] of [
    ['author-null', { authorId: null }], ['author-explicit', { authorId: EXPLICIT }],
    ['create-by-null', { createBy: null }], ['create-by-explicit', { createBy: EXPLICIT }],
    ['both-explicit', { authorId: EXPLICIT, createBy: PRIOR }],
    ['author-empty', { authorId: '' }], ['create-by-empty', { createBy: '' }],
  ]) add('create-' + name, 'create', { actor, dto });
  add('create-published-fallback', 'create', { actor, dto: { status: 1 }, approval: false });
  add('create-policy-before-actor', 'create', { actor: { ...actor, userId: '' }, dto: { status: 1 } });
  for (const [name, value] of [
    ['missing', UNDEFINED], ['null', null], ['empty', ''], ['explicit', EXPLICIT],
  ]) add('update-by-' + name, 'update', {
    actor, dto: name === 'missing' ? {} : { updateBy: value },
  });
  add('update-by-explicit-undefined', 'update', { actor, dto: { updateBy: UNDEFINED } });
  for (const [name, value] of [
    ['omitted', UNDEFINED], ['null', null], ['missing-user-id', { username: 'actor' }],
    ['null-user-id', { ...actor, userId: null }], ['empty-user-id', { ...actor, userId: '' }],
    ['numeric-zero-user-id', { ...actor, userId: 0 }], ['string-zero-user-id', { ...actor, userId: '0' }],
  ]) add('update-actor-' + name, 'update', { actor: value, omitActor: name === 'omitted', dto: {} });
  add('update-pending-metadata', 'update', { actor, status: 3, dto: {} });
  add('update-pending-content-before-audit', 'update', { actor, status: 3, dto: { content: null } });
  add('update-published-content', 'update', {
    actor, status: 1, dto: { content: 'Changed actor body' }, approval: false,
  });
  add('update-pg-committed-before-mongo-read-error', 'update', {
    actor, dto: {}, failure: 'mongo-get',
  });
  add('update-content-before-invalid-audit-pg-error', 'update', {
    actor, dto: { updateBy: '', content: 'Changed before invalid audit' },
  });
  for (const [name, meta] of [
    ['fallback', {}], ['null-fields', { authorId: null, createBy: null }],
    ['explicit-fields', { authorId: EXPLICIT, createBy: PRIOR }],
    ['invalid-audit', { createBy: '' }],
  ]) add('upload-' + name, 'upload', { actor, dto: meta });
  add('upload-omitted-actor', 'upload', { omitActor: true, dto: {} });
  add('upload-parser-error', 'upload', { actor, failure: 'parser' });
  add('upload-storage-error', 'upload', { actor, failure: 'storage' });
  for (const operation of ['approve', 'reject']) {
    for (const [name, args] of [
      ['omitted', []], ['undefined', [UNDEFINED, UNDEFINED]], ['null', [null, null]],
      ['empty-name', [ACTOR_ID, '']], ['null-name', [ACTOR_ID, null]],
      ['undefined-id', [UNDEFINED, 'Changed reviewer']],
      ['undefined-name', [ACTOR_ID, UNDEFINED]], ['invalid-id', ['', 'Reviewer']],
      ['numeric-zero-id', [0, 'Reviewer']],
    ]) add(operation + '-' + name, operation, { args });
    add(operation + '-missing-document-after-review-save', operation, {
      args: [ACTOR_ID, 'Changed reviewer'], missingDocument: true,
    });
    add(operation + '-document-save-error-after-review-save', operation, {
      args: [ACTOR_ID, 'Changed reviewer'], failure: 'pg-document-save',
    });
    add(operation + '-undefined-keeps-concurrent-reviewer', operation, {
      args: [UNDEFINED, UNDEFINED], concurrentReviewer: true,
    });
  }
  add('approve-undefined-with-null-prior', 'approve', { args: [UNDEFINED, UNDEFINED], nullPrior: true });
  add('approve-mongo-read-error-after-document-save', 'approve', {
    args: [ACTOR_ID, 'Reviewer'], failure: 'mongo-get',
  });
  add('approve-publisher-error-keeps-success', 'approve', {
    args: [ACTOR_ID, 'Reviewer'], failure: 'publisher',
  });
  add('reject-empty-before-reviewer-cast', 'reject', {
    args: ['', 'Reviewer'], comment: ' \t ',
  });
  return rows;
}

async function controllerEvidence(req) {
  const { DocumentController } = req('./dist/document/document.controller.js');
  const rows = [];
  for (const operation of ['approveReview', 'rejectReview']) {
    for (const [label, realName] of [['missing', UNDEFINED], ['null', null], ['empty', ''], ['explicit', 'Actor name']]) {
      const user = { ...actor };
      if (label !== 'missing') user.realName = decode(realName);
      else delete user.realName;
      const calls = [], review = {
        approveReview: async (...args) => { calls.push(args); return { synthetic: true }; },
        rejectReview: async (...args) => { calls.push(args); return { synthetic: true }; },
      };
      const controller = new DocumentController({}, review);
      const value = await controller[operation](REVIEW, { reviewComment: ' Comment ' }, user);
      rows.push({ name: operation + '-' + label, user: tag(user), calls: tag(calls), value: tag(value) });
    }
  }
  return rows;
}

async function main() {
  const exported = path.resolve(process.argv[2]), manifest = path.resolve(process.argv[3]);
  const output = path.resolve(process.argv[4]), database = process.argv[5];
  const workspace = path.resolve(__dirname, '../..');
  if (!/^knowledge_hub_legacy_v7_actor(?:_[a-z0-9]{1,16})?$/.test(database)) {
    throw new Error('Only a new dedicated v7 actor database is allowed');
  }
  if (!output.toLowerCase().startsWith((workspace + path.sep).toLowerCase()) || fs.existsSync(output)) {
    throw new Error('Evidence destination must be new and inside the Python workspace');
  }
  process.env.TZ = 'UTC';
  process.env.SNOWFLAKE_WORKER_ID = '37';
  process.env.SNOWFLAKE_OFFSET = '1704067200000';
  const source = sourceInfo(exported, manifest), { req } = source;
  const { Client } = req('pg'), mongoose = req('mongoose');
  const bson = require('node:module').createRequire(req.resolve('mongoose'))('bson');
  const { DataSource } = req('typeorm');
  const { DocumentEntity } = req('./dist/document/entities/document.entity.js');
  const { DocumentReviewEntity } = req('./dist/document/entities/document-review.entity.js');
  const { DocumentService } = req('./dist/document/document.service.js');
  const { DocumentReviewService } = req('./dist/document/document-review.service.js');
  const { DocumentContent, DocumentContentSchema } = req('./dist/document/schemas/document-content.schema.js');
  const config = { host: '127.0.0.1', port: 55432, user: 'kh_test', password: 'local-contract-only' };
  const control = new Client({ ...config, database: 'knowledge_hub_fastapi_test' });
  const mongoControl = new mongoose.mongo.MongoClient('mongodb://127.0.0.1:57017/admin');
  try {
    await control.connect();
    if ((await control.query('SELECT 1 FROM pg_database WHERE datname=$1', [database])).rowCount) {
      throw new Error('Refuse existing PostgreSQL actor database');
    }
    await mongoControl.connect();
    const existing = await mongoControl.db().admin().listDatabases({ filter: { name: database }, nameOnly: true });
    if (existing.databases.length) throw new Error('Refuse existing Mongo actor database');
    await control.query('CREATE DATABASE ' + database);
  } finally {
    await mongoControl.close();
    await control.end();
  }
  const pg = new Client({ ...config, database });
  let mongo, db;
  const observations = [], sql = [];
  const boundary = 'Fixed original v7 service/TypeORM/Mongoose; real dedicated PostgreSQL and Mongo. ' +
    'Direct controller samples bypass guards/DTO. Publisher/parser/object-storage ports are controlled, ' +
    'not real HTTP, broker, parser/S3, ES, or graph evidence. Invalid actor field types are direct-DI diagnostics.';
  try {
    await pg.connect();
    await pg.query(fs.readFileSync(path.join(exported, 'init-scripts/postgresql/init.sql'), 'utf8'));
    const logger = {
      logQuery: (query, parameters) => sql.push({ query, parameters: tag(parameters) }),
      logQueryError() {}, logQuerySlow() {}, logSchemaBuild() {}, logMigration() {}, log() {},
    };
    db = new DataSource({
      type: 'postgres', host: config.host, port: config.port, username: config.user,
      password: config.password, database, entities: [DocumentEntity, DocumentReviewEntity],
      synchronize: false, logging: ['query'], logger,
    });
    await db.initialize();
    mongo = await mongoose.createConnection('mongodb://127.0.0.1:57017/' + database).asPromise();
    const model = mongo.model(DocumentContent.name, DocumentContentSchema, 'document_content');
    await model.init();
    fs.mkdirSync(output, { recursive: true });
    fs.writeFileSync(path.join(output, 'source-build.json'), source.buildBytes, { flag: 'wx' });
    fs.writeFileSync(path.join(output, '.gitattributes'), 'source-build.json -text\n', { flag: 'wx' });
    fs.writeFileSync(path.join(output, 'capture.jsonl'), '', { flag: 'wx' });
    for (const encoded of recipes()) {
      const recipe = decode(encoded), trace = [], logs = [];
      await pg.query('TRUNCATE kh_document_review, kh_document');
      await model.collection.deleteMany({});
      const needsDocument = recipe.operation !== 'create' && recipe.operation !== 'upload' && !recipe.missingDocument;
      if (needsDocument) {
        await pg.query(
          'INSERT INTO kh_document(id,title,content_id,status,author_id,create_by,update_by,word_count,' +
          'publish_time,created_at,updated_at) VALUES($1,$2,$3,$4,$5,$5,$5,3,$6,$7,$7)',
          [ID, 'Synthetic actor document', CONTENT, recipe.status ??
              (recipe.operation === 'approve' || recipe.operation === 'reject' ? 3 : 0), PRIOR,
            recipe.status === 1 ? STAMP : null, STAMP],
        );
        await model.collection.insertOne({
          _id: new bson.ObjectId(CONTENT), documentId: ID, content: 'Stored actor body',
          contentLength: 17, contentSummary: 'Stored actor body', version: 7,
          deleted: false, createdAt: new Date(STAMP), updatedAt: new Date(STAMP),
        });
      }
      if (recipe.operation === 'approve' || recipe.operation === 'reject') {
        await pg.query(
          'INSERT INTO kh_document_review(id,document_id,reviewer_id,reviewer_name,before_status,created_at)' +
          ' VALUES($1,$2,$3,$4,0,$5)',
          [REVIEW, ID, recipe.nullPrior ? null : PRIOR, recipe.nullPrior ? null : 'Prior reviewer', STAMP],
        );
      }
      const fail = stage => { if (recipe.failure === stage) throw new Error('synthetic actor ' + stage + ' failure'); };
      const em = {
        create: (entity, fields) => { trace.push(['pg.create', entity.name, tag(fields)]); return db.manager.create(entity, fields); },
        findOne: async (entity, query) => { trace.push(['pg.find', entity.name, tag(query)]); return db.manager.findOne(entity, query); },
        save: async value => {
          const kind = value instanceof DocumentReviewEntity ? 'review' : 'document';
          trace.push(['pg.save', kind, tag(value)]);
          if (kind === 'review' && recipe.concurrentReviewer) {
            // External write after the service's pending read, before TypeORM's own save reload.
            const query = 'UPDATE kh_document_review SET reviewer_id=$1,reviewer_name=$2 WHERE id=$3';
            const parameters = [EXPLICIT, 'Concurrent reviewer', REVIEW];
            trace.push(['probe.concurrent-reviewer', query, parameters]);
            await pg.query(query, parameters);
          }
          fail('pg-' + kind + '-save');
          return db.manager.save(value);
        },
      };
      const content = {
        create: async value => { trace.push(['mongo.create', tag(value)]); return model.create(value); },
        deleteOne: async query => { trace.push(['mongo.delete', tag(query)]); return model.deleteOne(query); },
        updateOne: async (query, value) => { trace.push(['mongo.update', tag(query), tag(value)]); return model.updateOne(query, value); },
        findOne: query => ({ lean: async () => {
          trace.push(['mongo.get', tag(query)]); fail('mongo-get'); return model.findOne(query).lean();
        } }),
      };
      const publisher = {
        afterPublish: async (document, body) => {
          trace.push(['publisher.index', tag(document), tag(body)]); fail('publisher');
        },
        afterUnpublish: async id => { trace.push(['publisher.delete', tag(id)]); fail('publisher'); },
      };
      const review = new DocumentReviewService(em, content, publisher, {
        get: (_, fallback) => recipe.approval === false ? 'false' : fallback,
      });
      const parser = {
        isSupported: extension => { trace.push(['parser.supported', extension]); return extension === 'txt'; },
        supportedList: () => 'txt',
        parse: async file => { trace.push(['parser.parse', file.originalname]); fail('parser'); return 'Parsed actor body'; },
      };
      const storage = {
        isEnabled: () => true,
        uploadBytes: async (_, options) => {
          trace.push(['storage.upload', tag(options)]); fail('storage'); return 'http://synthetic.invalid/actor.txt';
        },
      };
      const service = new DocumentService(em, content, parser, storage, publisher, review);
      const loggerFor = name => ({
        log: message => logs.push([name, 'log', message]),
        warn: message => logs.push([name, 'warn', message]),
        error: message => logs.push([name, 'error', message]),
      });
      service.logger = loggerFor('documents');
      review.logger = loggerFor('reviews');
      const snapshot = async () => ({
        postgres: tag((await pg.query('SELECT * FROM kh_document ORDER BY id')).rows),
        reviews: tag((await pg.query('SELECT * FROM kh_document_review ORDER BY id')).rows),
        mongoEjson: bson.EJSON.stringify(await model.collection.find({}).sort({ _id: 1 }).toArray(), { relaxed: false }),
      });
      const before = await snapshot(), offset = sql.length, startedAt = new Date().toISOString();
      let result;
      try {
        let value;
        if (recipe.operation === 'create') {
          const dto = { title: 'Created actor document', content: 'Created actor body', ...recipe.dto };
          value = recipe.omitActor ? await service.create(dto) : await service.create(dto, recipe.actor);
        } else if (recipe.operation === 'update') {
          value = recipe.omitActor ? await service.update(ID, recipe.dto) : await service.update(ID, recipe.dto, recipe.actor);
        } else if (recipe.operation === 'upload') {
          const buffer = Buffer.from('Synthetic file input');
          const file = { originalname: 'actor.txt', buffer, size: buffer.length, mimetype: 'text/plain' };
          value = recipe.omitActor ?
            await service.uploadAndCreateDocument(file, recipe.dto) :
            await service.uploadAndCreateDocument(file, recipe.dto, recipe.actor);
        } else if (recipe.operation === 'approve') {
          value = recipe.args.length === 0 ? await review.approveReview(REVIEW) :
            await review.approveReview(REVIEW, ...recipe.args, ' Comment ');
        } else {
          value = await review.rejectReview(REVIEW, recipe.comment ?? ' Comment ', ...recipe.args);
        }
        result = { kind: 'success', value: tag(value) };
      } catch (error) {
        result = { kind: 'error', name: error.name, message: error.message, status: error.getStatus?.() ?? 500 };
      }
      const finishedAt = new Date().toISOString();
      const observation = {
        recipe: tag(encoded), startedAt, finishedAt, before, result, trace, logs,
        sql: sql.slice(offset), after: await snapshot(),
      };
      observations.push(observation);
      fs.appendFileSync(path.join(output, 'capture.jsonl'), JSON.stringify(observation) + '\n');
    }
    const controller = await controllerEvidence(req);
    writeArtifacts(output, { database, worker: '37', boundary, controller, observations },
      source, [__filename, require.resolve('./actor_source.cjs'), path.join(__dirname, 'actor_capture.py')]);
    console.log(JSON.stringify({ database, controller: controller.length, storage: observations.length, output }));
  } finally {
    if (mongo) await mongo.close();
    if (db?.isInitialized) await db.destroy();
    await pg.end();
  }
}
main().catch(error => { console.error(error.stack); process.exitCode = 1; });
