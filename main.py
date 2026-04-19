import asyncio
import logging
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message, CallbackQuery, LabeledPrice, PreCheckoutQuery,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = "8712491416:AAFpklxbPkZuoBZ7WLOTBZBygF32YsXmz9s"
CHANNEL_ID = -1002571541454
ADMIN_ID = 5156527481
ADMIN_CODE = "Test1988"

PRICE_NO_PIN = 15
PRICE_WITH_PIN = 25

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# Хранилище тест-режима
test_mode_users = set()


class AdStates(StatesGroup):
    waiting_for_text = State()
    waiting_for_name = State()
    waiting_for_pin_choice = State()
    waiting_for_payment = State()


def get_pin_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📌 С закрепом (+10 ⭐)", callback_data="pin_yes"),
            InlineKeyboardButton(text="📄 Без закрепа", callback_data="pin_no")
        ]
    ])
    return keyboard


@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "👋 Добро пожаловать в <b>Lane AD</b>!\n\n"
        "Здесь вы можете разместить рекламу в нашем канале.\n\n"
        "Используйте команду /newad чтобы создать новое объявление.",
        parse_mode="HTML"
    )


@dp.message(Command("newad"))
async def cmd_newad(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(AdStates.waiting_for_text)
    await message.answer(
        "📝 <b>Шаг 1 из 3</b>\n\n"
        "Отправьте текст вашей рекламы.\n\n"
        "<i>Это будет основное содержание поста в канале.</i>",
        parse_mode="HTML"
    )


@dp.message(Command("testmode"))
async def cmd_testmode(message: Message):
    if message.from_user.id != ADMIN_ID:
        await message.answer("❌ У вас нет доступа к этой команде.")
        return
    await message.answer("Введите секретный код:")


@dp.message(AdStates.waiting_for_text)
async def process_ad_text(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("❌ Пожалуйста, отправьте текстовое сообщение.")
        return

    await state.update_data(ad_text=message.text)
    await state.set_state(AdStates.waiting_for_name)
    await message.answer(
        "✏️ <b>Шаг 2 из 3</b>\n\n"
        "Теперь введите <b>название</b> вашей рекламы.\n\n"
        "Оно будет отображаться внизу поста в формате:\n"
        "<i>Реклама \"Ваше название\"</i>",
        parse_mode="HTML"
    )


@dp.message(AdStates.waiting_for_name)
async def process_ad_name(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("❌ Пожалуйста, отправьте текстовое сообщение.")
        return

    # Проверяем если это секретный код от админа
    if message.from_user.id == ADMIN_ID and message.text == ADMIN_CODE:
        test_mode_users.add(ADMIN_ID)
        await message.answer("✅ Тест-режим активирован! Цена: 0 ⭐")
        await state.clear()
        return

    await state.update_data(ad_name=message.text)
    await state.set_state(AdStates.waiting_for_pin_choice)

    data = await state.get_data()
    ad_text = data['ad_text']
    ad_name = message.text

    preview = f"{ad_text}\n\n<i>Реклама \"{ad_name}\"</i>"

    await message.answer(
        f"👁 <b>Предпросмотр вашего поста:</b>\n\n"
        f"{preview}\n\n"
        f"{'─' * 30}",
        parse_mode="HTML"
    )

    await message.answer(
        "📌 <b>Шаг 3 из 3</b>\n\n"
        "Выберите тип размещения:\n\n"
        "• <b>Без закрепа</b> — 15 ⭐\n"
        "• <b>С закрепом</b> — 25 ⭐ (+10 ⭐ за закреп)",
        parse_mode="HTML",
        reply_markup=get_pin_keyboard()
    )


@dp.callback_query(F.data.in_(["pin_yes", "pin_no"]), AdStates.waiting_for_pin_choice)
async def process_pin_choice(callback: CallbackQuery, state: FSMContext):
    with_pin = callback.data == "pin_yes"
    user_id = callback.from_user.id

    # Определяем цену
    if user_id in test_mode_users:
        price = 0
    else:
        price = PRICE_WITH_PIN if with_pin else PRICE_NO_PIN

    await state.update_data(with_pin=with_pin, price=price)
    await state.set_state(AdStates.waiting_for_payment)

    pin_text = "📌 С закрепом" if with_pin else "📄 Без закрепа"

    await callback.message.edit_text(
        f"✅ Вы выбрали: <b>{pin_text}</b>\n\n"
        f"💫 Стоимость размещения: <b>{price} ⭐</b>",
        parse_mode="HTML"
    )

    if price == 0:
        # Тест-режим — публикуем бесплатно
        await publish_ad(callback.message, state, user_id)
        await callback.answer()
        return

    # Отправляем инвойс
    prices = [LabeledPrice(label="Реклама в канале", amount=price)]

    data = await state.get_data()
    with_pin_label = "с закрепом" if with_pin else "без закрепа"

    await callback.message.answer_invoice(
        title="💎 Размещение рекламы",
        description=f"Публикация рекламного поста {with_pin_label} в канале",
        payload=f"ad_payment_{user_id}",
        currency="XTR",
        prices=prices,
        start_parameter="ad_payment"
    )

    await callback.answer()


@dp.pre_checkout_query()
async def pre_checkout(pre_checkout_query: PreCheckoutQuery):
    await pre_checkout_query.answer(ok=True)


@dp.message(F.successful_payment)
async def successful_payment(message: Message, state: FSMContext):
    await message.answer(
        "✅ <b>Оплата прошла успешно!</b>\n\n"
        "Публикуем вашу рекламу...",
        parse_mode="HTML"
    )
    await publish_ad(message, state, message.from_user.id)


async def publish_ad(message: Message, state: FSMContext, user_id: int):
    data = await state.get_data()

    if not data:
        await message.answer("❌ Данные о рекламе не найдены. Начните заново /newad")
        return

    ad_text = data.get('ad_text', '')
    ad_name = data.get('ad_name', '')
    with_pin = data.get('with_pin', False)

    post_text = f"{ad_text}\n\n<i>Реклама \"{ad_name}\"</i>"

    try:
        sent_message = await bot.send_message(
            chat_id=CHANNEL_ID,
            text=post_text,
            parse_mode="HTML"
        )

        if with_pin:
            await bot.pin_chat_message(
                chat_id=CHANNEL_ID,
                message_id=sent_message.message_id,
                disable_notification=False
            )

        pin_info = " и закреплён 📌" if with_pin else ""

        await message.answer(
            f"🎉 <b>Ваша реклама успешно опубликована{pin_info}!</b>\n\n"
            f"Спасибо за использование <b>Lane AD</b>!\n\n"
            f"Для нового объявления используйте /newad",
            parse_mode="HTML"
        )

        # Очищаем тест-режим после публикации
        if user_id in test_mode_users:
            test_mode_users.discard(user_id)

    except Exception as e:
        logging.error(f"Ошибка публикации: {e}")
        await message.answer(
            "❌ Произошла ошибка при публикации. Свяжитесь с администратором.",
            parse_mode="HTML"
        )

    await state.clear()


# Обработчик секретного кода на любом этапе
@dp.message(F.text == ADMIN_CODE)
async def handle_secret_code(message: Message, state: FSMContext):
    if message.from_user.id == ADMIN_ID:
        test_mode_users.add(ADMIN_ID)
        await state.clear()
        await message.answer(
            "✅ <b>Тест-режим активирован!</b>\n\n"
            "Теперь вы можете разместить рекламу бесплатно (0 ⭐).\n"
            "Начните с команды /newad",
            parse_mode="HTML"
        )
    else:
        await message.answer("❌ Неверный код.")


async def main():
    logging.info("Бот запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())