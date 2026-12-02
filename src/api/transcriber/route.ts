import { Router } from 'express';
import { TranscriberBudgetController } from './controller';

export function transcriberBudgetRouter(controller = new TranscriberBudgetController()): Router {
    const router = Router();
    router.get('/', controller.page);
    router.post('/global', controller.saveGlobal);
    router.post('/user', controller.saveUser);
    return router;
}
export default transcriberBudgetRouter();
