"""Step-by-step creation (/new) and editing (/edit) of setups in private chat."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from setups_bot.bot import keyboards as kb
from setups_bot.bot.access import AccessPolicy, IsMember, IsOwner
from setups_bot.bot.callbacks import AgentCb, MapCb, TagCb, TagKind, Wizard, WizardCb
from setups_bot.bot.draft import Draft
from setups_bot.bot.states import Wizard as St
from setups_bot.bot.utils import author_of, edit_or_send
from setups_bot.catalog import Catalog
from setups_bot.db.repository import Repository
from setups_bot.domain import render
from setups_bot.domain.ids import normalize_code
from setups_bot.domain.models import MediaKind, Status
from setups_bot.domain.validation import (
    MAX_MEDIA,
    ValidationError,
    validate_description,
    validate_setup,
)
from setups_bot.services.publisher import Publisher

DESCRIPTION_HINT = (
    "✍️ Напиши опис.\n\n"
    "<b>Перший рядок</b> — коротка назва для індексу (напр. «Ретейк B через маркет»).\n"
    "Далі — деталі: звідки ставити, коли використовувати, нюанси."
)


async def _draft(state: FSMContext) -> Draft:
    return Draft.load(await state.get_data())


async def _save(state: FSMContext, draft: Draft) -> None:
    await state.update_data(draft.dump())


def _tags_text(draft: Draft, catalog: Catalog) -> str:
    agent = catalog.agent(draft.agent)
    game_map = catalog.map(draft.map)
    lines = [f"🏷 <b>Теги · {agent.title} · {game_map.name}</b>"]
    lines.append("Сайт і сторона — обов'язкові, решта — за бажанням.")
    if draft.is_edit:
        lines.append("<i>Сайт змінити не можна — він входить в ID сетапу.</i>")
    return "\n".join(lines)


# ---- start -----------------------------------------------------------------------------------


async def cmd_new(message: Message, state: FSMContext, catalog: Catalog) -> None:
    await state.clear()
    await state.set_state(St.agent)
    await _save(state, Draft())
    await message.answer("🧩 Новий сетап. Обери агента:", reply_markup=kb.agents(catalog))


async def cmd_edit(
    message: Message, command: CommandObject, state: FSMContext, repo: Repository
) -> None:
    code = normalize_code(command.args or "")
    setup = await repo.get_by_code(code) if code else None
    if setup is None or not setup.is_visible:
        await message.answer("Використання: <code>/edit KJ-ASC-B-03</code>")
        return
    await state.clear()
    await _save(state, Draft.from_setup(setup))
    await state.set_state(St.description)
    await message.answer(
        f"✏️ Редагування <b>{setup.code}</b>.\n"
        "Медіа змінити не можна (обмеження Telegram) — тільки опис і теги.\n\n" + DESCRIPTION_HINT,
        reply_markup=kb.keep_description(),
    )


# ---- agent & map -----------------------------------------------------------------------------


async def on_agent(
    cb: CallbackQuery, callback_data: AgentCb, state: FSMContext, catalog: Catalog
) -> None:
    draft = await _draft(state)
    draft.agent = catalog.agent(callback_data.code).code
    await _save(state, draft)
    await state.set_state(St.map)
    await edit_or_send(
        cb, f"Агент: <b>{catalog.agent(draft.agent).title}</b>\nОбери карту:", kb.maps(catalog)
    )
    await cb.answer()


async def on_map(
    cb: CallbackQuery, callback_data: MapCb, state: FSMContext, catalog: Catalog
) -> None:
    draft = await _draft(state)
    draft.map = catalog.map(callback_data.code).code
    await _save(state, draft)
    await state.set_state(St.media)
    await edit_or_send(
        cb,
        f"<b>{catalog.agent(draft.agent).title} · {catalog.map(draft.map).name}</b>\n\n"
        f"📸 Надішли скріни та/або відео (до {MAX_MEDIA}), можна альбомом.\n"
        "Порядок: де стати → куди цілитись → результат.",
        kb.media_controls(0),
    )
    await cb.answer()


# ---- media -----------------------------------------------------------------------------------


async def on_media(message: Message, state: FSMContext, album: list[Message] | None = None) -> None:
    draft = await _draft(state)
    dropped = 0
    for item in album or [message]:
        if item.photo:
            added = draft.add_media(MediaKind.PHOTO, item.photo[-1].file_id)  # largest size
        elif item.video:
            added = draft.add_media(MediaKind.VIDEO, item.video.file_id)
        else:
            continue
        dropped += not added
    await _save(state, draft)
    text = f"Отримано медіа: <b>{len(draft.media)}/{MAX_MEDIA}</b>."
    if dropped:
        text += f"\n⚠️ {dropped} шт. не влізли в ліміт."
    await message.answer(text, reply_markup=kb.media_controls(len(draft.media)))


async def on_media_wrong(message: Message, state: FSMContext) -> None:
    draft = await _draft(state)
    await message.answer(
        "Очікую фото або відео. Файли-документи не підтримуються — надсилай як медіа.",
        reply_markup=kb.media_controls(len(draft.media)),
    )


async def on_media_reset(cb: CallbackQuery, state: FSMContext) -> None:
    draft = await _draft(state)
    draft.media.clear()
    await _save(state, draft)
    await edit_or_send(cb, "Медіа очищено. Надсилай заново.", kb.media_controls(0))
    await cb.answer()


async def on_media_done(cb: CallbackQuery, state: FSMContext) -> None:
    draft = await _draft(state)
    if not any(kind == MediaKind.PHOTO for kind, _ in draft.media):
        await cb.answer("Потрібен хоча б один скріншот.", show_alert=True)
        return
    await state.set_state(St.description)
    await edit_or_send(cb, DESCRIPTION_HINT)
    await cb.answer()


# ---- description -----------------------------------------------------------------------------


async def on_description(message: Message, state: FSMContext, catalog: Catalog) -> None:
    assert message.text is not None
    try:
        text = validate_description(message.text)  # plain text; escaped at render time
    except ValidationError as exc:
        await message.answer(f"⚠️ {exc}")
        return
    draft = await _draft(state)
    draft.description = text
    await _save(state, draft)
    await state.set_state(St.tags)
    await message.answer(_tags_text(draft, catalog), reply_markup=kb.tags(catalog, draft))


async def on_keep_description(cb: CallbackQuery, state: FSMContext, catalog: Catalog) -> None:
    draft = await _draft(state)
    await state.set_state(St.tags)
    await edit_or_send(cb, _tags_text(draft, catalog), kb.tags(catalog, draft))
    await cb.answer()


# ---- tags ------------------------------------------------------------------------------------


async def on_tag(
    cb: CallbackQuery, callback_data: TagCb, state: FSMContext, catalog: Catalog
) -> None:
    draft = await _draft(state)
    value = callback_data.value
    match callback_data.kind:
        case TagKind.SITE if not draft.is_edit:
            draft.site = value
        case TagKind.SIDE:
            draft.side = value
        case TagKind.PURPOSE:
            draft.toggle(draft.purposes, value)
        case TagKind.UTILITY:
            draft.toggle(draft.utility, value)
    await _save(state, draft)
    if isinstance(cb.message, Message):
        await cb.message.edit_reply_markup(reply_markup=kb.tags(catalog, draft))
    await cb.answer()


async def on_tags_done(
    cb: CallbackQuery,
    state: FSMContext,
    catalog: Catalog,
    publisher: Publisher,
    access: AccessPolicy,
) -> None:
    draft = await _draft(state)
    setup = draft.to_setup(author_of(cb.from_user))
    try:
        validate_setup(setup, catalog)
    except ValidationError as exc:
        await cb.answer(str(exc), show_alert=True)
        return
    await state.set_state(St.confirm)
    await cb.answer()
    if isinstance(cb.message, Message):
        await cb.message.delete()
    await publisher.send_preview(
        cb.from_user.id,
        setup,
        "👆 Так виглядатиме пост. Все правильно?",
        kb.confirm(is_owner=access.is_owner(cb.from_user.id), is_edit=draft.is_edit),
    )


async def on_retag(cb: CallbackQuery, state: FSMContext, catalog: Catalog) -> None:
    draft = await _draft(state)
    await state.set_state(St.tags)
    await edit_or_send(cb, _tags_text(draft, catalog), kb.tags(catalog, draft))
    await cb.answer()


# ---- finish ----------------------------------------------------------------------------------


async def on_publish(cb: CallbackQuery, state: FSMContext, publisher: Publisher) -> None:
    draft = await _draft(state)
    await cb.answer("Публікую…")
    setup = await publisher.publish(draft.to_setup(author_of(cb.from_user)))
    await state.clear()
    assert setup.message_ids
    link = render.message_link(publisher.group_id, setup.thread_id, setup.message_ids[0])
    await edit_or_send(cb, f'✅ Опубліковано: <a href="{link}">{setup.code}</a>')


async def on_submit(
    cb: CallbackQuery,
    state: FSMContext,
    repo: Repository,
    publisher: Publisher,
    access: AccessPolicy,
) -> None:
    draft = await _draft(state)
    setup = await repo.add(draft.to_setup(author_of(cb.from_user)).with_(status=Status.PENDING))
    await state.clear()
    await cb.answer()
    await edit_or_send(cb, "📨 Надіслано на перевірку. Я напишу, коли його опублікують.")
    assert setup.pk is not None
    await publisher.send_preview(
        access.owner_id,
        setup,
        f"🆕 Сетап на перевірку від {setup.author.display} (#{setup.pk})",
        kb.moderation(setup.pk),
    )


async def on_save(
    cb: CallbackQuery, state: FSMContext, repo: Repository, publisher: Publisher
) -> None:
    draft = await _draft(state)
    assert draft.edit_pk is not None
    original = await repo.get(draft.edit_pk)
    if original is None:
        await cb.answer("Сетап вже видалено.", show_alert=True)
        await state.clear()
        return
    updated = original.with_(
        description=draft.description,
        side=draft.side,
        purposes=tuple(draft.purposes),
        utility=tuple(draft.utility),
    )
    await publisher.update(updated)
    await state.clear()
    await cb.answer()
    await edit_or_send(cb, f"💾 Збережено: <b>{updated.code}</b>")


async def on_cancel(cb: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await edit_or_send(cb, "Скасовано.")
    await cb.answer()


def build_router() -> Router:
    router = Router(name="wizard")
    router.message.filter(F.chat.type == "private")
    router.callback_query.filter(F.message.chat.type == "private")
    router.message.register(cmd_new, Command("new"), IsMember())
    router.message.register(cmd_edit, Command("edit"), IsOwner())
    router.callback_query.register(on_agent, St.agent, AgentCb.filter())
    router.callback_query.register(on_map, St.map, MapCb.filter())
    router.message.register(on_media, St.media, F.photo | F.video)
    router.message.register(on_media_wrong, St.media)
    router.callback_query.register(
        on_media_reset, St.media, WizardCb.filter(F.action == Wizard.MEDIA_RESET)
    )
    router.callback_query.register(
        on_media_done, St.media, WizardCb.filter(F.action == Wizard.MEDIA_DONE)
    )
    router.message.register(on_description, St.description, F.text)
    router.callback_query.register(
        on_keep_description, St.description, WizardCb.filter(F.action == Wizard.KEEP_DESCRIPTION)
    )
    router.callback_query.register(on_tag, St.tags, TagCb.filter())
    router.callback_query.register(
        on_tags_done, St.tags, WizardCb.filter(F.action == Wizard.TAGS_DONE)
    )
    router.callback_query.register(on_retag, St.confirm, WizardCb.filter(F.action == Wizard.RETAG))
    router.callback_query.register(
        on_publish, St.confirm, WizardCb.filter(F.action == Wizard.PUBLISH), IsOwner()
    )
    router.callback_query.register(
        on_submit, St.confirm, WizardCb.filter(F.action == Wizard.SUBMIT)
    )
    router.callback_query.register(
        on_save, St.confirm, WizardCb.filter(F.action == Wizard.SAVE), IsOwner()
    )
    router.callback_query.register(on_cancel, WizardCb.filter(F.action == Wizard.CANCEL))
    return router
