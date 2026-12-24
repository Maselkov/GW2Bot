"""Server, channel and user settings commands."""
import pytest
from discord import Locale

import subject


async def test_chat_link_previews_can_be_disabled_and_reenabled():
    commands = subject.SettingsCommands()
    assert await commands.run("previewchatlinks", enabled=False) == "Chat link preview is now disabled."
    assert 10 in commands.previews_disabled()
    assert await commands.run("previewchatlinks", enabled=False) == "Chat link preview is aleady disabled."
    assert await commands.run("previewchatlinks", enabled=True) == "Chat link preview is now enabled."
    assert 10 not in commands.previews_disabled()


async def test_disabled_chat_link_previews_survive_a_restart():
    commands = subject.SettingsCommands()
    await commands.run("previewchatlinks", enabled=False)
    commands.start()
    await commands.load()
    assert commands.previews_disabled() == {10}


@pytest.mark.parametrize("in_guild", [True, False], ids=["server", "dm"])
async def test_users_opt_out_of_chat_link_previews_and_back_in(in_guild):
    commands = subject.SettingsCommands()
    assert await commands.previews_link() and await commands.previews_link(in_guild=False)
    # Wherever the command is run, it applies in servers and DMs
    assert await commands.set_own_previews(False, in_guild=in_guild) == (
        "The bot no longer looks for chat links in your messages, in any server or in DMs.", True)
    assert not await commands.previews_link()
    assert not await commands.previews_link(in_guild=False)
    # Others' messages are still previewed
    assert await commands.previews_link(user_id=2)
    assert await commands.previews_link(user_id=2, in_guild=False)
    assert await commands.set_own_previews(True, in_guild=in_guild) == (
        "The bot now previews the chat links you post, except in servers that turned previews off.", True)
    assert await commands.previews_link()
    assert await commands.previews_link(in_guild=False)


async def test_users_chat_link_preview_choice_survives_a_restart():
    commands = subject.SettingsCommands()
    await commands.set_own_previews(False)
    await commands.set_own_previews(False, user_id=2)
    await commands.set_own_previews(True, user_id=2)
    commands.start()
    await commands.load()
    assert not await commands.previews_link()
    assert not await commands.previews_link(in_guild=False)
    assert await commands.previews_link(user_id=2)
    # Opting back in is remembered too
    await commands.set_own_previews(True)
    commands.start()
    await commands.load()
    assert await commands.previews_link()


async def test_chat_link_preview_opt_out_keeps_the_users_other_settings():
    commands = subject.SettingsCommands()
    await commands.users.update(1, {"language": "de"})
    await commands.set_own_previews(False)
    assert (await commands.users.get(1))["language"] == "de"
    await commands.set_own_previews(True)
    assert await commands.users.get(1) == {"_id": 1, "language": "de"}


async def test_server_and_user_chat_link_preview_switches_are_independent():
    commands = subject.SettingsCommands()
    await commands.run("previewchatlinks", enabled=False)
    # Opting (back) in doesn't override the server
    await commands.set_own_previews(True)
    assert not await commands.previews_link()
    assert await commands.previews_link(in_guild=False)
    # Nor does the server turning previews on override the user
    await commands.set_own_previews(False)
    await commands.run("previewchatlinks", enabled=True)
    assert not await commands.previews_link()
    assert await commands.previews_link(user_id=2)


async def test_chat_link_preview_opt_out_is_confirmed_in_the_users_language():
    commands = subject.SettingsCommands()
    reply, _ = await commands.set_own_previews(False, locale=Locale.german)
    assert reply == (
        "Der Bot sucht in Euren Nachrichten nicht mehr nach Chatcodes, weder auf Servern noch in Direktnachrichten.")


async def test_force_account_names_already_enabled():
    commands = subject.SettingsCommands()
    first = await commands.run("server_force_account_names", enabled=True)
    assert first.startswith("Automatic account names enabled.")
    assert await commands.run("server_force_account_names", enabled=True) == (
        "Forced account names are already enabled"
    )
    commands.cog.force_guild_account_names.assert_awaited_once()
    assert await commands.run("server_force_account_names", enabled=False) == "Forced account names disabled"
    assert (await commands.guilds.get(10))["force_account_names"] is False


async def test_evtc_channel_follows_the_enabled_option():
    commands = subject.SettingsCommands()
    channel = commands.channel(500)
    reply = await commands.run("evtc_channel", enabled=True, channel=channel, autodelete=True)
    assert reply.startswith("Automatic EVTC processing enabled.")
    # Asking to enable again keeps it enabled (it used to toggle)
    await commands.run("evtc_channel", enabled=True, channel=channel, autodelete=False)
    assert (await commands.channels.get(500))["evtc"] == {"enabled": True, "autodelete": False}
    reply = await commands.run("evtc_channel", enabled=False, channel=channel, autodelete=False)
    assert reply == "Automatic EVTC processing disabled"
    assert (await commands.channels.get(500))["evtc"]["enabled"] is False


# --- EVTC uploads -------------------------------------------------------------


async def test_evtc_uploads_need_an_enabled_channel_in_servers():
    uploads = subject.EvtcUploads()
    assert await uploads.post("log.zevtc") == (False, False)
    await uploads.channels.update(500, {"evtc.enabled": True, "evtc.autodelete": False})
    assert await uploads.post("log.zevtc") == (True, False)
    assert await uploads.post("log.zevtc", channel_id=501) == (False, False)


async def test_evtc_uploads_are_always_processed_in_dms():
    uploads = subject.EvtcUploads()
    assert await uploads.post("log.zevtc", in_guild=False) == (True, False)


async def test_evtc_autodelete():
    uploads = subject.EvtcUploads()
    await uploads.channels.update(500, {"evtc.enabled": True, "evtc.autodelete": True})
    assert await uploads.post("log.evtc") == (True, True)
    # Without Manage Messages the upload is processed but kept
    assert await uploads.post("log.evtc", can_manage=False) == (True, False)


async def test_non_evtc_attachments_are_ignored():
    uploads = subject.EvtcUploads()
    await uploads.channels.update(500, {"evtc.enabled": True})
    assert await uploads.post("screenshot.png") == (False, False)
    assert await uploads.post("screenshot.png", in_guild=False) == (False, False)
