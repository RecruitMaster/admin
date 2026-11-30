import process from 'node:process';
import { adminSessionMaxAge } from './admin-session';

export default {
    SECRET: process.env.SESSION_SECRET ?? 'secret',
    MAX_AGE: adminSessionMaxAge(process.env.ADMIN_SESSION_MAX_AGE),
    ROLLING: true,
    SECURE: Boolean(process.env.SESSION_SECURE),
};
