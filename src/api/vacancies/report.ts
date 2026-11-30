export type VacancyFilters = {
    q: string;
    status: string;
    from: string;
    to: string;
    sort: string;
    page: number;
    hideDemo: string;
};
const statuses = ['all', 'public', 'private', 'draft', 'archived'];
const orders: Record<string, string> = {
    newest: 'v.created_at DESC,v.id DESC',
    responses: 'coalesce(a.respondents,0) DESC,v.created_at DESC,v.id DESC',
    fewest: 'coalesce(a.respondents,0) ASC,v.created_at DESC,v.id DESC',
    last: 'a.last_response DESC NULLS LAST,v.id DESC',
};
export function parseFilters(raw: Record<string, unknown>): VacancyFilters {
    function text(key: string, fallback = '') {
        const v = raw[key];
        if (v === undefined) return fallback;
        if (typeof v !== 'string') throw Error('INVALID_FILTER');
        return v.trim();
    }
    const q = text('q').replace(/\s+/g, ' '),
        status = text('status', 'all'),
        sort = text('sort', 'newest');
    const from = text('from'),
        to = text('to'),
        pageText = text('page', '1');
    const demo = raw.hideDemo;
    const hideDemo =
        Array.isArray(demo) && demo.length === 2 && demo[0] === '0' && demo[1] === '1' ? '1' : text('hideDemo', '1');
    if (!['0', '1'].includes(hideDemo)) throw Error('INVALID_FILTER');
    const validDate = (s: string) =>
        !s ||
        (/^\d{4}-\d{2}-\d{2}$/.test(s) &&
            s.slice(0, 4) >= '2000' &&
            s.slice(0, 4) <= '2100' &&
            new Date(s + 'T00:00:00Z').toISOString().slice(0, 10) === s);
    if (
        q.length > 200 ||
        !statuses.includes(status) ||
        !Object.hasOwn(orders, sort) ||
        !validDate(from) ||
        !validDate(to) ||
        (from && to && from > to) ||
        !/^[1-9]\d{0,5}$/.test(pageText)
    )
        throw Error('INVALID_FILTER');
    return { q, status, sort, from, to, page: Number(pageText), hideDemo };
}
export function vacancyQuery(f: VacancyFilters) {
    const args: unknown[] = [];
    const bind = (value: unknown) => {
        args.push(value);
        return '$' + args.length;
    };
    const where: string[] = [];
    if (f.hideDemo === '1') where.push(`lower(btrim(v.position_name)) <> ${bind('менеджер по подбору персонала')}`);
    if (f.q) {
        const p = bind('%' + f.q.replace(/[\\%_]/g, '\\$&') + '%');
        where.push(
            `(v.position_name ILIKE ${p} ESCAPE '\\' OR concat_ws(' ',u.name,u.surname) ILIKE ${p} ESCAPE '\\' OR concat_ws(' ',u.surname,u.name) ILIKE ${p} ESCAPE '\\' OR u.company_name ILIKE ${p} ESCAPE '\\' OR u.email ILIKE ${p} ESCAPE '\\')`,
        );
    }
    const state: Record<string, string> = {
        public: 'v.is_public=true AND v.status=1',
        private: 'v.is_public=false AND v.status=1',
        draft: 'v.status=2',
        archived: 'v.status=3',
    };
    if (f.status !== 'all') where.push('(' + state[f.status] + ')');
    if (f.from) where.push(`v.created_at>=(${bind(f.from)}::date::timestamp AT TIME ZONE 'Europe/Moscow')`);
    if (f.to) where.push(`v.created_at<((${bind(f.to)}::date+1)::timestamp AT TIME ZONE 'Europe/Moscow')`);
    const base = `FROM vacancy v LEFT JOIN "user" u ON u.id=v.user_id ${where.length ? 'WHERE ' + where.join(' AND ') : ''}`;
    // Aggregate applications separately from candidate_vacancy, so joins never multiply either count.
    const sql = `WITH selected AS (SELECT v.*,u.name,u.surname,u.email,u.company_name ${base}),
    applications AS (
      SELECT e.vacancy_id,count(DISTINCT e.candidate_id)::int AS respondents,
      count(*) FILTER(WHERE e.candidate_id IS NULL)::int AS unlinked,
      max(e.submitted_at) AS last_response
      FROM external_application e JOIN selected s ON s.id=e.vacancy_id
      WHERE e.submitted_at IS NOT NULL GROUP BY e.vacancy_id
    ), pipeline AS (
      SELECT cv.vacancy_id,count(DISTINCT cv.candidate_id)::int AS in_pipeline,
      count(DISTINCT cv.candidate_id) FILTER(WHERE NOT EXISTS (
        SELECT 1 FROM external_application e WHERE e.vacancy_id=cv.vacancy_id
        AND e.candidate_id=cv.candidate_id AND e.submitted_at IS NOT NULL
      ))::int AS without_response
      FROM candidate_vacancy cv JOIN selected s ON s.id=cv.vacancy_id GROUP BY cv.vacancy_id
    )
    SELECT v.id,v.position_name,v.user_id,v.name,v.surname,v.email,v.company_name,
      v.is_public,v.status,v.created_at,v.public_published_at,
      coalesce(a.respondents,0)::int AS respondents,coalesce(a.unlinked,0)::int AS unlinked,
      a.last_response,coalesce(p.in_pipeline,0)::int AS in_pipeline,
      coalesce(p.without_response,0)::int AS without_response
    FROM selected v LEFT JOIN applications a ON a.vacancy_id=v.id
    LEFT JOIN pipeline p ON p.vacancy_id=v.id ORDER BY ${orders[f.sort]}
    LIMIT 30 OFFSET ${bind((f.page - 1) * 30)}`;
    return { sql, args, countSql: 'SELECT count(*)::int AS total ' + base, countArgs: args.slice(0, -1) };
}
export async function loadReport(db: { query(sql: string, args?: any[]): Promise<any[]> }, f: VacancyFilters) {
    const q = vacancyQuery(f);
    const [count] = await db.query(q.countSql, q.countArgs);
    const rows = await db.query(q.sql, q.args);
    return { rows, total: count.total, page: f.page, totalPages: Math.ceil(count.total / 30) };
}
export function reportUrl(f: VacancyFilters, page = f.page) {
    const params = new URLSearchParams({ ...f, page: String(page) } as unknown as Record<string, string>);
    return '/vacancies?' + params.toString();
}
