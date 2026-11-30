import ms from 'ms';

export function adminSessionMaxAge(value?: string): number {
    const parsed = value ? ms(value as ms.StringValue) : undefined;
    return typeof parsed === 'number' && Number.isFinite(parsed) && parsed > 0 ? parsed : 8 * 60 * 60 * 1000;
}
