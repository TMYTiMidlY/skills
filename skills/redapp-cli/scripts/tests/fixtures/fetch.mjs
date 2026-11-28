import fs from 'node:fs/promises';

export async function compatibleFetch(input, { events }) {
  await fs.appendFile(events, new URL(input).pathname + '\n');
  return { ok: true };
}
