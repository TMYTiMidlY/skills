// Use the selected npm CLI's own transport, with a fresh probe at each credential write boundary.
import { spawnSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';

const [entry, python, credentials, job, ...args] = process.argv.slice(2);
try {
  const entryUrl = pathToFileURL(entry);
  const { main } = await import(entryUrl);
  const { PATHS } = await import(new URL('../config.mjs', entryUrl));
  const { compatibleFetch } = await import(new URL('../fetch.mjs', entryUrl));
  const { toResultError } = await import(new URL('../errors.mjs', entryUrl));
  const paths = [PATHS.REFRESH_CLI_OAUTH_TOKEN, PATHS.EXCHANGE_CLI_OAUTH_TOKEN];
  if (typeof main !== 'function' || typeof compatibleFetch !== 'function' ||
      typeof toResultError !== 'function' || !paths.every(path => typeof path === 'string' && path.startsWith('/'))) {
    throw new Error('Unsupported redapp package');
  }
  const script = new URL('./redapp_safe.py', import.meta.url);
  let blocked = false;
  const fetchImpl = (input, init) => {
    const path = new URL(input).pathname;
    if (paths.some(endpoint => path.endsWith(endpoint))) {
      const exchange = path.endsWith(PATHS.EXCHANGE_CLI_OAUTH_TOKEN);
      const checkArgs = [fileURLToPath(script), '_check', credentials];
      if (exchange) checkArgs.push(job);
      const check = spawnSync(python, checkArgs, { stdio: 'ignore' });
      if (check.status !== 0) {
        blocked = true;
        throw new Error('Credential write preflight failed');
      }
    }
    return compatibleFetch(input, init);
  };
  try {
    await main(args, process.env, { fetchImpl });
  } catch (error) {
    const { code } = toResultError(error);
    process.stdout.write('RESULT_JSON:' + JSON.stringify({
      status: 'error', code: blocked ? 'CREDENTIAL_WRITE_UNSAFE' : code
    }) + '\n');
    process.exitCode = 1;
  }
} catch {
  process.stdout.write('RESULT_JSON:{"status":"error","code":"UNSUPPORTED_CLI_PACKAGE"}\n');
  process.exitCode = 1;
}
