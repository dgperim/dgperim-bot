"""
bot.py — Bot de compras da DGPerim (discord.py 2.x, slash commands).

Comandos:
  /pix pacote:<1/5/10/30 bilhões>
      Gera o Pix copia-e-cola + QR Code do pacote, com txid único.
      Pode ser usado no canal de ticket pelo cliente ou pela equipe.
  /confirmar-pagamento usuario:<@user> pacote:<1/5/10/30 bilhões>
      Só Dono ou Suporte DGPerim. Dá o cargo Cliente ao comprador e
      posta em #vendas marcando a pessoa.
  /precos
      Mostra a tabela de preços dos tokens Muse na DGPerim.

Configuração: veja .env.example. Nenhum ID é adivinhado — se
VENDAS_CHANNEL_ID / CLIENTE_ROLE_ID / SUPORTE_ROLE_ID / DONO_ROLE_ID
não estiverem no .env, o comando avisa e não executa.
"""

from __future__ import annotations

import io
import logging
import os
from decimal import Decimal
from urllib.parse import urlparse

import aiohttp
from aiohttp import web
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

from pix import formatar_brl, gerar_payload, gerar_qr_bytes

load_dotenv()

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("dgperim-bot")

# ---------------------------------------------------------------------------
# Preços — DGPerim (valores em reais)
# ---------------------------------------------------------------------------
PACOTES = {
    "1": {
        "rotulo": "1 bilhão",
        "tokens": "1 bilhão de tokens",
        "valor": Decimal("54.00"),
        "oficial": Decimal("108.00"),
    },
    "5": {
        "rotulo": "5 bilhões",
        "tokens": "5 bilhões de tokens",
        "valor": Decimal("134.50"),
        "oficial": Decimal("269.00"),
    },
    "10": {
        "rotulo": "10 bilhões",
        "tokens": "10 bilhões de tokens",
        "valor": Decimal("269.00"),
        "oficial": Decimal("538.00"),
    },
    "30": {
        "rotulo": "30 bilhões",
        "tokens": "30 bilhões de tokens",
        "valor": Decimal("727.50"),
        "oficial": Decimal("1455.00"),
    },
}

ESCOLHAS_PACOTE = [
    app_commands.Choice(name="1 bilhão — R$ 54,00", value="1"),
    app_commands.Choice(name="5 bilhões — R$ 134,50", value="5"),
    app_commands.Choice(name="10 bilhões — R$ 269,00", value="10"),
    app_commands.Choice(name="30 bilhões — R$ 727,50", value="30"),
]

COR_DGPERIM = 0x0038FF  # azul DGPerim


# ---------------------------------------------------------------------------
# Configuração (.env)
# ---------------------------------------------------------------------------
def _id_env(nome: str) -> int | None:
    valor = (os.getenv(nome) or "").strip()
    if not valor:
        return None
    try:
        return int(valor)
    except ValueError:
        log.warning("Variável %s inválida no .env: %r", nome, valor)
        return None


class Config:
    token = (os.getenv("DISCORD_TOKEN") or "").strip()
    guild_id = _id_env("GUILD_ID")
    pix_key = (os.getenv("PIX_KEY") or "").strip()
    pix_nome = (os.getenv("PIX_MERCHANT_NAME") or "DGPerim").strip()
    pix_cidade = (os.getenv("PIX_MERCHANT_CITY") or "Sao Paulo").strip()
    vendas_channel_id = _id_env("VENDAS_CHANNEL_ID")
    cliente_role_id = _id_env("CLIENTE_ROLE_ID")
    suporte_role_id = _id_env("SUPORTE_ROLE_ID")
    dono_role_id = _id_env("DONO_ROLE_ID")


# ---------------------------------------------------------------------------
# Bot
# ---------------------------------------------------------------------------
intents = discord.Intents.default()
intents.members = True  # necessário para dar o cargo Cliente
intents.message_content = True

# Proxy de saída da VM (se houver): o discord.py não lê as variáveis
# de ambiente de proxy sozinho, então passamos explicitamente. Sem
# isso a conexão direta ao Discord falha. Em hospedagem sem proxy,
# as variáveis não existem e o bot conecta direto.
_PROXY_URL = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or None
_PROXY_AUTH = None
if _PROXY_URL:
    _pu = urlparse(_PROXY_URL)
    if _pu.username:
        _PROXY_AUTH = aiohttp.BasicAuth(_pu.username, _pu.password or "")

bot = commands.Bot(command_prefix="!", intents=intents, proxy=_PROXY_URL, proxy_auth=_PROXY_AUTH)


async def _start_health_server():
    """Servidor HTTP mínimo para o health check da hospedagem (Render).

    No plano gratuito o bot roda como Web Service e precisa responder
    na porta $PORT. Não interfere no Discord.
    """
    async def _health(request):
        return web.Response(text="ok")

    port = int(os.getenv("PORT", "10000"))
    app = web.Application()
    app.router.add_get("/health", _health)
    app.router.add_get("/", _health)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    log.info("Health check na porta %s", port)


@bot.event
async def on_ready():
    log.info("Bot online como %s (id=%s)", bot.user, bot.user.id if bot.user else "?")
    if not getattr(bot, "_health_started", False):
        bot._health_started = True
        bot.loop.create_task(_start_health_server())
    try:
        if Config.guild_id:
            guild = discord.Object(id=Config.guild_id)
            await bot.tree.sync(guild=guild)
            log.info("Comandos sincronizados no servidor %s", Config.guild_id)
        else:
            await bot.tree.sync()
            log.info("Comandos sincronizados globalmente (pode demorar até 1h).")
    except Exception:
        log.exception("Falha ao sincronizar os slash commands.")


def _embed_precos() -> discord.Embed:
    embed = discord.Embed(
        title="💎 Tokens Muse — Preços DGPerim",
        description=(
            "Mesmo crédito oficial da Muse, direto na sua conta — com até 50% OFF.\n"
            "Para comprar, abra um ticket em #abrir-ticket."
        ),
        color=COR_DGPERIM,
    )
    for chave, pacote in PACOTES.items():
        embed.add_field(
            name=f"{pacote['rotulo']} de tokens",
            value=(
                f"**{formatar_brl(pacote['valor'])}**"
                f"  (oficial {formatar_brl(pacote['oficial'])})"
            ),
            inline=False,
        )
    embed.set_footer(text="DGPerim | Sites & Sistemas — @dgperim")
    return embed


# ---------------------------------------------------------------------------
# /precos
# ---------------------------------------------------------------------------
@bot.tree.command(name="precos", description="Mostra a tabela de preços dos tokens Muse.")
async def precos(interaction: discord.Interaction):
    await interaction.response.send_message(embed=_embed_precos())


# ---------------------------------------------------------------------------
# /pix
# ---------------------------------------------------------------------------
@bot.tree.command(
    name="pix",
    description="Gera o Pix (copia-e-cola + QR Code) do pacote escolhido.",
)
@app_commands.describe(pacote="Pacote de tokens Muse que você quer comprar")
@app_commands.choices(pacote=ESCOLHAS_PACOTE)
async def pix(interaction: discord.Interaction, pacote: str):
    if pacote not in PACOTES:
        await interaction.response.send_message(
            "Pacote inválido. Escolha 1, 5, 10 ou 30 bilhões.",
            ephemeral=True,
        )
        return

    if not Config.pix_key:
        await interaction.response.send_message(
            "⚠️ A chave Pix ainda não foi configurada no bot. "
            "Avise a equipe da DGPerim.",
            ephemeral=True,
        )
        return

    dados = PACOTES[pacote]
    await interaction.response.defer()  # gera o QR antes de responder

    try:
        payload, txid = gerar_payload(
            chave_pix=Config.pix_key,
            nome=Config.pix_nome,
            cidade=Config.pix_cidade,
            valor=dados["valor"],
            descricao=f"Tokens Muse {dados['rotulo']}",
        )
        qr_bytes = gerar_qr_bytes(payload)
    except ValueError as exc:
        await interaction.followup.send(str(exc), ephemeral=True)
        return

    arquivo = discord.File(qr_bytes, filename=f"pix-dgperim-{pacote}b.png")
    embed = discord.Embed(
        title=f"💳 Pagamento via Pix — {dados['tokens']}",
        description=(
            f"**Valor: {formatar_brl(dados['valor'])}**\n"
            f"Identificador da venda (txid): `{txid}`\n\n"
            "1️⃣ Escaneie o QR Code **ou** copie o código abaixo.\n"
            "2️⃣ Pague o **valor exato**.\n"
            "3️⃣ Envie o comprovante aqui no ticket — a equipe confirma "
            "e libera seus tokens."
        ),
        color=COR_DGPERIM,
    )
    embed.set_image(url=f"attachment://pix-dgperim-{pacote}b.png")
    embed.set_footer(text="DGPerim | Sites & Sistemas — @dgperim")

    await interaction.followup.send(
        content=f"```\n{payload}\n```",
        embed=embed,
        file=arquivo,
    )


# ---------------------------------------------------------------------------
# /confirmar-pagamento — só Dono ou Suporte DGPerim
# ---------------------------------------------------------------------------
@bot.tree.command(
    name="confirmar-pagamento",
    description="Confirma o pagamento, dá o cargo Cliente e avisa em #vendas. (Equipe)",
)
@app_commands.describe(
    usuario="Quem comprou (marque a pessoa)",
    pacote="Pacote de tokens comprado",
)
@app_commands.choices(pacote=ESCOLHAS_PACOTE)
async def confirmar_pagamento(
    interaction: discord.Interaction,
    usuario: discord.Member,
    pacote: str,
):
    if pacote not in PACOTES:
        await interaction.response.send_message(
            "Pacote inválido. Escolha 1, 5, 10 ou 30 bilhões.",
            ephemeral=True,
        )
        return

    # 1) Conferir se os IDs foram configurados — sem adivinhar nada.
    faltando = []
    if not Config.cliente_role_id:
        faltando.append("CLIENTE_ROLE_ID")
    if not Config.vendas_channel_id:
        faltando.append("VENDAS_CHANNEL_ID")
    if not Config.suporte_role_id and not Config.dono_role_id:
        faltando.append("SUPORTE_ROLE_ID ou DONO_ROLE_ID")
    if faltando:
        await interaction.response.send_message(
            "⚠️ O bot ainda não foi configurado para confirmar vendas. "
            "Faltam no .env: " + ", ".join(faltando) + ".",
            ephemeral=True,
        )
        return

    # 2) Só a equipe pode confirmar.
    cargos_autor = {cargo.id for cargo in interaction.user.roles}  # type: ignore[attr-defined]
    cargos_equipe = {
        role_id
        for role_id in (Config.dono_role_id, Config.suporte_role_id)
        if role_id
    }
    if not (cargos_autor & cargos_equipe):
        await interaction.response.send_message(
            "⛔ Só quem tem o cargo Dono ou Suporte DGPerim pode confirmar pagamentos.",
            ephemeral=True,
        )
        return

    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "Este comando só funciona dentro do servidor da DGPerim.",
            ephemeral=True,
        )
        return

    dados = PACOTES[pacote]
    await interaction.response.defer()

    # 3) Dar o cargo Cliente.
    cargo_cliente = guild.get_role(Config.cliente_role_id)  # type: ignore[arg-type]
    if cargo_cliente is None:
        await interaction.followup.send(
            "⚠️ Cargo Cliente não encontrado no servidor. "
            "Confira o CLIENTE_ROLE_ID no .env.",
            ephemeral=True,
        )
        return
    try:
        await usuario.add_roles(cargo_cliente, reason=f"Compra confirmada: {dados['tokens']}")
    except discord.Forbidden:
        await interaction.followup.send(
            "⛔ O bot não tem permissão para dar cargos. "
            "O cargo do bot precisa estar ACIMA do cargo Cliente na lista de cargos.",
            ephemeral=True,
        )
        return

    # 4) Avisar em #vendas marcando o comprador.
    canal_vendas = guild.get_channel(Config.vendas_channel_id)  # type: ignore[arg-type]
    if canal_vendas is None or not isinstance(canal_vendas, discord.TextChannel):
        await interaction.followup.send(
            "⚠️ Canal #vendas não encontrado no servidor. "
            "Confira o VENDAS_CHANNEL_ID no .env. "
            f"O cargo Cliente foi dado a {usuario.mention}, mas a venda não foi anunciada.",
            ephemeral=True,
        )
        return

    await canal_vendas.send(
        f"🎉 {usuario.mention} comprou {dados['tokens']} — {formatar_brl(dados['valor'])}"
    )

    await interaction.followup.send(
        f"✅ Pagamento confirmado! {usuario.mention} recebeu o cargo Cliente "
        f"e a venda de {dados['tokens']} ({formatar_brl(dados['valor'])}) "
        "foi anunciada em #vendas."
    )


if __name__ == "__main__":
    if not Config.token:
        raise SystemExit(
            "DISCORD_TOKEN não definido. Copie .env.example para .env e preencha o token."
        )
    bot.run(Config.token)
