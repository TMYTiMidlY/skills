import fs from 'node:fs/promises';
import path from 'node:path';
import { setTimeout } from 'node:timers/promises';
import { PATHS } from '../config.mjs';

const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aF8sAAAAASUVORK5CYII=', 'base64');

export async function main(args, env, { fetchImpl }) {
  const credentials = path.join(env.SKILLHUB_UPLOAD_HOME, 'credentials.json');
  const mode = args[0];
  const result = value => console.log('RESULT_JSON:' + JSON.stringify(value));
  if (mode === 'preview') {
    const previewUrl = 'xhsdiscover://fixture_develop';
    const qrCodePath = args[args.indexOf('--qr-out') + 1];
    await fs.writeFile(qrCodePath, png);
    return result({ status: 'ok', data: { previewUrl, qrCodePath, accessToken: 'synthetic-only' } });
  }
  const qrCodePath = path.join(env.SKILLHUB_UPLOAD_HOME, 'auth-qr.png');
  const events = path.join(env.SKILLHUB_UPLOAD_HOME, '..', 'events');
  const request = resource => fetchImpl(new URL(resource, 'https://fixture.invalid'), { events });
  if (args.includes('--refresh-fixture')) {
    await request(PATHS.REFRESH_CLI_OAUTH_TOKEN);
    await fs.writeFile(credentials, '{"synthetic":true}');
    return result({ status: 'ok', credentials: { loggedIn: true } });
  }
  const prompt = {
    type: 'auth_device_code',
    userCode: 'FAKE-ONLY',
    authorizeH5Url: 'https://fixture.invalid/authorize',
    authorizeCommonUrl: 'xhsdiscover://fixture',
    qrCodePath,
  };
  await fs.writeFile(qrCodePath, png);
  await fs.writeFile(path.join(env.SKILLHUB_UPLOAD_HOME, 'pending-auth.json'),
    JSON.stringify({ ...prompt, expiresAtMs: Date.now() + 60_000 }));
  process.stdout.write('PROMPT:');
  await setTimeout(5);
  process.stdout.write(JSON.stringify(prompt) + '\n');
  const approve = path.join(env.SKILLHUB_UPLOAD_HOME, '..', 'approve');
  for (let attempt = 0; attempt < 240; attempt++) {
    try {
      await fs.access(approve);
      await request(PATHS.EXCHANGE_CLI_OAUTH_TOKEN);
      const pending = credentials + '.next';
      await fs.writeFile(pending, '{"synthetic":true}', { mode: 0o600 });
      await fs.rename(pending, credentials);
      return result({ status: 'ok', command: 'login', credentials: { loggedIn: true, refreshToken: 'synthetic-only' } });
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
    await setTimeout(100);
  }
  throw new Error('test approval timed out');
}
