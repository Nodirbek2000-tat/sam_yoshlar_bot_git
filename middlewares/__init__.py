from aiogram import Dispatcher

from loader import dp
from .private_only import PrivateOnlyMiddleware
from .service_cleaner import ServiceCleanerMiddleware
from .throttling import ThrottlingMiddleware


if __name__ == "middlewares":
    # Guruhdagi kirdi-chiqdi xabarlari — quyidagi to'siqdan oldin o'chirilishi kerak
    dp.middleware.setup(ServiceCleanerMiddleware())
    # Avval chat turini tekshiramiz: guruh/kanalga javob umuman ketmasin
    dp.middleware.setup(PrivateOnlyMiddleware())
    dp.middleware.setup(ThrottlingMiddleware())
