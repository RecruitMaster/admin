import { Router } from 'express';
import AppDataSource from '@/config/database';
import { loadReport, parseFilters, reportUrl } from './report';
const router = Router();
router.get('/', async (req, res) => {
    res.setHeader('Cache-Control', 'private, no-store');
    if (!req.session.user) return res.status(403).send('Нет доступа');
    try {
        const [admin] = await AppDataSource.query('SELECT role,status FROM "user" WHERE id=$1 AND deleted_at IS NULL', [
            req.session.user.id,
        ]);
        if (!admin || ![7, 8].includes(admin.role) || admin.status !== 2) return res.status(403).send('Нет доступа');
        let filters;
        try {
            filters = parseFilters(req.query);
        } catch {
            return res.status(400).send('Проверьте поиск, даты, статус и номер страницы.');
        }
        const report = await AppDataSource.transaction('REPEATABLE READ', async (manager) => {
            await manager.query('SET TRANSACTION READ ONLY');
            await manager.query("SET LOCAL statement_timeout='15000ms'");
            return loadReport(manager, filters);
        });
        const formatDate = (value: any) =>
            value
                ? new Intl.DateTimeFormat('ru-RU', {
                      timeZone: 'Europe/Moscow',
                      dateStyle: 'short',
                      timeStyle: 'short',
                  }).format(new Date(value))
                : '—';
        return res.render('vacancies', {
            filters,
            report,
            formatDate,
            pageUrl: (page: number) => reportUrl(filters, page),
        });
    } catch {
        return res
            .status(503)
            .send(
                'Не удалось загрузить вакансии и отклики. Данные временно недоступны; отсутствие ответа не означает нулевое число откликов.',
            );
    }
});
export default router;
