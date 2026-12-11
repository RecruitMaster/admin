import { readLive } from './email-live/service';
import { recruiterTabContext } from './activity-tabs';
import { readReminder } from './onboarding-reminder/service';
import { testSmtpStatus } from './email-test/config';
import { readTestPanel } from './email-test/service';
import { readObserver } from './email-observer/service';
import { readDraftEditor } from './email-drafts/drafts';
import { randomBytes } from 'node:crypto';
import { TEMPLATES, REASONS } from './email-readiness/policy';
import { recruiterLifecycle, ORIGIN_SOURCES, ORIGIN_METHODS } from './lifecycle';
import { Request, Response } from 'express';
import AppDataSource from '@/config/database';
import { activitySummary, activityEvents } from './activity-report';
const ACTIVITY_ACTIONS: Record<string, string> = {
    'candidate.origin_recorded': 'Зафиксирован источник кандидата',
    'candidate.origin_updated': 'Изменён источник кандидата',
    'transcriber.first_open': 'Первое зафиксированное открытие AI-транскрибатора',
    'transcriber.first_upload': 'Первая принятая загрузка записи с начала учёта',
    'onboarding.completed': 'Завершил онбординг',
    'promotion.requested': 'Отправил заявку на продвижение',
    'promotion.cancelled': 'Отменил заявку на продвижение',
    'promotion.reviewed': 'Изменён статус заявки на продвижение',
    'vacancy.created': 'Создал вакансию',
    'vacancy.updated': 'Изменил вакансию',
    'vacancy.archived': 'Отправил вакансию в архив',
    'vacancy.viewed': 'Открыл вакансию',
    'candidate.created': 'Добавил кандидата',
    'candidate.deleted': 'Удалил кандидата',
    'candidate.updated': 'Изменил анкету',
    'candidate.viewed': 'Открыл анкету',
    'candidate.stage_changed': 'Обновил статус кандидата',
    'candidate.added_to_vacancy': 'Добавил кандидатов в вакансию',
    'candidate.comment_added': 'Добавил комментарий к кандидату',
    'vacancy.comment_added': 'Добавил комментарий к вакансии',
    'meeting.created': 'Назначил встречу',
    'meeting.deleted': 'Удалил встречу',
    'profile.updated': 'Изменил свой профиль',
    'candidate.import_requested': 'Отправил резюме на импорт',
    'report.export_requested': 'Запросил выгрузку статистики',
    'candidate.resume_uploaded': 'Загрузил резюме',
};
export async function recruiterActivityPage(req: Request, res: Response) {
    res.setHeader('Cache-Control', 'private, no-store');
    if (!req.session.user) return res.status(403).send('Нет доступа');
    const [administrator] = await AppDataSource.query('SELECT role,status FROM "user" WHERE id=$1', [
        req.session.user.id,
    ]);
    if (!administrator || ![7, 8].includes(administrator.role) || administrator.status !== 2)
        return res.status(403).send('Нет доступа');
    const id = String(req.params.id);
    if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id))
        return res.status(400).send('Некорректный рекрутер');
    const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Moscow' }).format(new Date());
    const from = typeof req.query.from === 'string' ? req.query.from : today,
        to = typeof req.query.to === 'string' ? req.query.to : today,
        action = typeof req.query.action === 'string' ? req.query.action : '',
        vacancyId = typeof req.query.vacancyId === 'string' ? req.query.vacancyId : '',
        originSource = typeof req.query.originSource==='string'?req.query.originSource:'',
        originMethod = typeof req.query.originMethod==='string'?req.query.originMethod:'',
        page = Number(req.query.page ?? 1);
    const date = (v: string) =>
        /^\d{4}-\d{2}-\d{2}$/.test(v) &&
        Number(v.slice(0,4))>0 && !isNaN(Date.parse(v)) && new Date(v).toISOString().slice(0, 10) === v;
    if (
        (originSource&&!Object.hasOwn(ORIGIN_SOURCES,originSource)) ||
        (originMethod&&!Object.hasOwn(ORIGIN_METHODS,originMethod)) ||
        !date(from) ||
        !date(to) ||
        from > to ||
        Date.parse(to) - Date.parse(from) > 366 * 86400000 ||
        (action && !Object.hasOwn(ACTIVITY_ACTIONS, action)) ||
        (vacancyId && !/^[0-9a-f-]{36}$/i.test(vacancyId)) ||
        !Number.isInteger(page) ||
        page < 1 ||
        page > 100000
    )
        return res.status(400).send('Проверьте фильтры журнала');
    const [recruiter] = await AppDataSource.query('SELECT id,name,surname FROM "user" WHERE id=$1 AND role=2', [id]);
    if (!recruiter) return res.status(404).send('Рекрутер не найден');
    try {
        const summary = await activitySummary(AppDataSource, id, null),
            log = await activityEvents(AppDataSource, id, null, {
                from,
                to,
                action: action || undefined,
                vacancyId: vacancyId || undefined,
                page, originSource, originMethod,
            });
        const lifecycle = await recruiterLifecycle(AppDataSource,id);
        const time = (seconds: number) => {
            const m = Math.floor(seconds / 60);
            return m >= 60
                ? `${Math.floor(m / 60)} ч ${m % 60} мин`
                : seconds > 0 && seconds < 60
                  ? 'Меньше минуты'
                  : `${m} мин`;
        };
        const dateTime = (value: string) => new Date(value).toLocaleString('ru-RU', { timeZone: 'Europe/Moscow' });
        const pageUrl = (n: number) =>
            '/users/' +
            encodeURIComponent(id) +
            '/activity?' +
            new URLSearchParams({ from, to, action, vacancyId, originSource, originMethod, page: String(n), tab:'activity' }).toString();
        if(!req.session.personalMailToken)req.session.personalMailToken=randomBytes(32).toString('hex');
        return res.render('recruiter-activity', {
            activityTabs:recruiterTabContext(req.query,id,{from,to,action,vacancyId,originSource,originMethod,page}),
            emailDraftEditor:await readDraftEditor(AppDataSource,id,req.query.emailScenario,lifecycle.emailReadiness.state),
            emailObserver:await readObserver(AppDataSource,id,lifecycle.emailReadiness.state),
            emailLive:await readLive(AppDataSource,id),
            emailReminder:await readReminder(AppDataSource,id),
            emailTestSmtp:testSmtpStatus(),
            emailTest:await readTestPanel(AppDataSource,id),
            emailActionToken:req.session.personalMailToken,emailTemplates:TEMPLATES,emailReasons:REASONS,
            recruiter,
            summary,
            log,
            lifecycle, originSources: ORIGIN_SOURCES, originMethods: ORIGIN_METHODS,
            filters: { from, to, action, vacancyId, originSource, originMethod },
            labels: ACTIVITY_ACTIONS,
            time,
            dateTime,
            pageUrl,
        });
    } catch (e) {
        if ((e as any)?.code === '42P01')
            return res.status(503).send('Учёт активности ещё не подключён к серверу ATS.');
        throw e;
    }
}
