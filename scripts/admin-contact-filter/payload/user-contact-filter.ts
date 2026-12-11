export type ContactFilter = '' | 'yes' | 'no';

export function parseContactFilter(value: unknown): ContactFilter {
    if (value === undefined || value === '') return '';
    if (value === 'yes' || value === 'no') return value;
    throw new Error('Invalid contact filter');
}

// Match the values displayed in the Contacts column, including legacy text
// that cannot safely become a link. Account/login email alone is not a contact.
// The alias is internal and fixed by UsersController, never a request value.
const savedText = (key: string) =>
    `regexp_replace(COALESCE(to_jsonb("user")->>'${key}', ''), '^[[:space:]]+|[[:space:]]+$', '', 'g')`;
const contactEmail = savedText('public_email');
export const HAS_USER_CONTACTS_SQL = `(
    ${savedText('public_phone')} <> ''
    OR regexp_replace(${savedText('public_telegram_username')}, '^@', '') <> ''
    OR ${savedText('public_max_url')} <> ''
    OR (${contactEmail} <> '' AND lower(${contactEmail}) <> lower(${savedText('email')}))
)`;

export function applyContactFilter<T extends { andWhere: (sql: string, parameters: Record<string, unknown>) => unknown }>(
    builder: T, value: ContactFilter | undefined,
): T {
    const filter = parseContactFilter(value);
    if (filter) builder.andWhere(filter === 'yes' ? HAS_USER_CONTACTS_SQL : `NOT ${HAS_USER_CONTACTS_SQL}`, {});
    return builder;
}
