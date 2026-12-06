import { config } from 'dotenv';
import { fileURLToPath } from 'node:url';

// The project's .env file is in the repository root. npm runs the server's scripts from
// server/, so the file is named by its location, not looked up in the working directory.
// Variables already set in the environment take precedence over the file.
config({ path: fileURLToPath(new URL('../../../.env', import.meta.url)) });

export interface EnvironmentConfig {
  port: number;
  clientUrl: string;
  databaseUrl: string;
}

export const env: Readonly<EnvironmentConfig> = Object.freeze({
  port: Number(process.env.PORT || 4000),
  clientUrl: process.env.CLIENT_URL || 'http://localhost:5173',
  databaseUrl:
    process.env.DATABASE_URL ||
    'postgresql://postgres:postgres@localhost:5432/signal_shop',
});
