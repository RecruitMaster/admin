/** USD values are stored as integer millionths; never round a floating point price. */
export const MAX_BUDGET_USD_MICROS = 10_000_000_000;

export function parseBudgetUsd(value: unknown): number | null {
    if (typeof value !== 'string') return null;
    const match = /^(\d{1,5})(?:[.,](\d{0,6}))?$/.exec(value.trim());
    if (!match) return null;
    const amount = Number(match[1]) * 1_000_000 + Number((match[2] ?? '').padEnd(6, '0'));
    return Number.isSafeInteger(amount) && amount >= 0 && amount <= MAX_BUDGET_USD_MICROS ? amount : null;
}

export function formatBudgetUsd(micros: number): string {
    if (!Number.isSafeInteger(micros) || micros < 0) return '—';
    const whole = Math.floor(micros / 1_000_000);
    const fraction = (micros % 1_000_000).toString().padStart(6, '0').replace(/0+$/, '');
    return fraction ? `${whole}.${fraction}` : String(whole);
}

/** One USD micro is exactly five credit millionths; storage remains in USD micros. */
export function formatCreditsFromUsdMicros(micros: number): string {
    if (!Number.isSafeInteger(micros) || micros < 0) return '—';
    const creditMillionths = BigInt(micros) * 5n;
    const whole = creditMillionths / 1_000_000n;
    const fraction = (creditMillionths % 1_000_000n).toString().padStart(6, '0').replace(/0+$/, '');
    return fraction ? `${whole}.${fraction}` : String(whole);
}

/** Read-only balances round to tenths; editable limits must use the exact formatter above. */
export function formatCreditBalanceFromUsdMicros(micros: number): string {
    if (!Number.isSafeInteger(micros) || micros < 0) return '—';
    const tenths = (BigInt(micros) + 10_000n) / 20_000n;
    const whole = tenths / 10n;
    const fraction = tenths % 10n;
    return fraction ? `${whole}.${fraction}` : String(whole);
}

export function parseCreditsToUsdMicros(value: string): number | null {
    if (typeof value !== 'string') return null;
    const match = /^(\d{1,5})(?:[.,](\d{0,6}))?$/.exec(value.trim());
    if (!match) return null;
    const creditMillionths = Number(match[1]) * 1_000_000 + Number((match[2] ?? '').padEnd(6, '0'));
    if (!Number.isSafeInteger(creditMillionths) || creditMillionths < 0 ||
        creditMillionths > MAX_BUDGET_USD_MICROS * 5 || creditMillionths % 5 !== 0) return null;
    return creditMillionths / 5;
}
