import type { DataSource } from 'typeorm';

export type AdminContact = { label: string; value: string; href: string | null };
export type AdminUserContacts = { email: string; emailHref: string | null; items: AdminContact[] };

const text = (value: unknown): string => typeof value === 'string' ? value.trim() : '';
const emailHref = (value: string): string | null =>
    /^[^\s@<>"?&#]+@[^\s@<>"?&#]+\.[^\s@<>"?&#]+$/.test(value)
        ? `mailto:${encodeURIComponent(value)}` : null;

export function formatAdminContacts(row: Record<string, unknown>): AdminUserContacts {
    const email = text(row.email), items: AdminContact[] = [];
    const phone = text(row.public_phone);
    const normalizedPhone = phone.replace(/[\s().-]/g, '');
    const validPhone = /^\+[1-9]\d{7,14}$/.test(normalizedPhone);
    if (phone) items.push({ label: 'Телефон', value: phone, href: validPhone ? `tel:${normalizedPhone}` : null });
    if (phone && (row.public_phone_whatsapp === true || row.public_phone_whatsapp === 'true')) {
        items.push({ label: 'WhatsApp', value: phone, href: validPhone ? `https://wa.me/${normalizedPhone.slice(1)}` : null });
    }
    const telegram = text(row.public_telegram_username).replace(/^@/, '');
    if (telegram) items.push({ label: 'Telegram', value: `@${telegram}`,
        href: /^[a-zA-Z][a-zA-Z0-9_]{4,31}$/.test(telegram) ? `https://t.me/${telegram}` : null });
    const max = text(row.public_max_url);
    if (max) items.push({ label: 'MAX', value: max,
        href: /^https:\/\/max\.ru\/(?:u\/)?[A-Za-z0-9_-]+\/?$/.test(max) ? max : null });
    const publicEmail = text(row.public_email);
    if (publicEmail && publicEmail.toLowerCase() !== email.toLowerCase()) {
        items.push({ label: 'Контактный email', value: publicEmail, href: emailHref(publicEmail) });
    }
    return { email, emailHref: emailHref(email), items };
}

// One read for the displayed page; no per-user queries or contact mutations.
// JSON key extraction tolerates an optional MAX column on older installations.
export async function readAdminUserContacts(db: Pick<DataSource, 'query'>, ids: string[]): Promise<Map<string, AdminUserContacts>> {
    if (!ids.length) return new Map();
    const rows: Record<string, unknown>[] = await db.query(`
        SELECT u.id, u.email,
            to_jsonb(u)->>'public_phone' AS public_phone,
            to_jsonb(u)->>'public_phone_whatsapp' AS public_phone_whatsapp,
            to_jsonb(u)->>'public_telegram_username' AS public_telegram_username,
            to_jsonb(u)->>'public_max_url' AS public_max_url,
            to_jsonb(u)->>'public_email' AS public_email
        FROM "user" u WHERE u.id = ANY($1::uuid[])`, [ids]);
    return new Map(rows.map(row => [String(row.id), formatAdminContacts(row)]));
}
