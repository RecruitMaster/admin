import { NextFunction, Request, Response } from 'express';

export const checkSessionAndSetUser = async (req: Request, res: Response, next: NextFunction) => {
    if (!req.session.user) {
        // Browser pages return to login; API requests retain an explicit forbidden response.
        if (req.method === 'GET' && !req.xhr &&
            (req.get('Sec-Fetch-Mode') === 'navigate' || req.get('Accept')?.includes('text/html'))) {
            return res.redirect('/auth/login');
        }
        return res.status(403).json({ message: 'Forbidden' });
    }

    res.locals.user = req.session.user;
    next();
};
