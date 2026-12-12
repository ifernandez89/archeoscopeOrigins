/**
 * ArcheoScope Origins - Database Bootstrap Script (Bun + PostgreSQL + Prisma)
 *
 * Ensures the target database (default: archeoscopeorigins_bd) exists,
 * pushes the Prisma schema, and applies prisma/init_archeoscopeorigins_bd.sql.
 *
 * Usage:
 *   bun run db:setup
 */

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { Client } from "pg";

const DEFAULT_DB_NAME = "archeoscopeorigins_bd";

function parseDatabaseUrl(rawUrl: string) {
  const url = new URL(rawUrl);
  const dbName = url.pathname.replace(/^\//, "") || DEFAULT_DB_NAME;
  const adminUrl = new URL(rawUrl);
  adminUrl.pathname = "/postgres";
  return {
    targetUrl: url.toString(),
    adminUrl: adminUrl.toString(),
    dbName,
    host: url.hostname,
    port: url.port || "5432",
    user: url.username,
  };
}

async function ensureDatabaseExists(adminUrl: string, dbName: string) {
  if (!/^[a-zA-Z_][a-zA-Z0-9_]*$/.test(dbName)) {
    throw new Error(`Invalid PostgreSQL database identifier: ${dbName}`);
  }

  const client = new Client({ connectionString: adminUrl });
  await client.connect();
  try {
    const res = await client.query("SELECT 1 FROM pg_database WHERE datname = $1", [dbName]);
    if (res.rowCount === 0) {
      console.log(`[db:setup] Creating database "${dbName}"...`);
      await client.query(`CREATE DATABASE "${dbName}"`);
      console.log(`[db:setup] Database "${dbName}" created.`);
    } else {
      console.log(`[db:setup] Database "${dbName}" already exists.`);
    }
  } finally {
    await client.end();
  }
}

async function runPrismaPush() {
  console.log("[db:setup] Pushing Prisma schema with Bun...");
  const proc = Bun.spawn(["bunx", "prisma", "db", "push", "--skip-generate"], {
    stdout: "inherit",
    stderr: "inherit",
    env: process.env,
  });
  const exitCode = await proc.exited;
  if (exitCode !== 0) {
    throw new Error(`prisma db push failed with exit code ${exitCode}`);
  }
}

async function applyOperationalSql(targetUrl: string) {
  const sqlPath = resolve(import.meta.dir, "..", "prisma", "init_archeoscopeorigins_bd.sql");
  const sql = readFileSync(sqlPath, "utf8");
  console.log(`[db:setup] Applying ${sqlPath}...`);

  const client = new Client({ connectionString: targetUrl });
  await client.connect();
  try {
    await client.query(sql);
    const tablesRes = await client.query(
      "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name",
    );
    const tables = tablesRes.rows.map((r: { table_name: string }) => r.table_name);
    console.log(`[db:setup] Ready! Public tables/views (${tables.length}):`);
    for (const t of tables) {
      console.log(`  - ${t}`);
    }
  } finally {
    await client.end();
  }
}

async function main() {
  const rawUrl = process.env.DATABASE_URL;
  if (!rawUrl) {
    console.error(
      "[db:setup] ERROR: DATABASE_URL is not set in .env.\n" +
        `Set DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@localhost:5432/${DEFAULT_DB_NAME} and re-run.`,
    );
    process.exit(1);
  }

  const info = parseDatabaseUrl(rawUrl);
  console.log(`[db:setup] Target: ${info.user}@${info.host}:${info.port}/${info.dbName}`);

  try {
    await ensureDatabaseExists(info.adminUrl, info.dbName);
    await runPrismaPush();
    await applyOperationalSql(info.targetUrl);
    console.log(`[db:setup] Database "${info.dbName}" initialized successfully.`);
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    console.error(`[db:setup] Failed: ${message}`);
    console.error(
      "[db:setup] Verify PostgreSQL is running and DATABASE_URL in .env has the right host, port, and password.",
    );
    process.exit(1);
  }
}

await main();
