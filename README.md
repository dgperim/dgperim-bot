# Bot de Compras — DGPerim 🤖💳

Bot do Discord da DGPerim para vender os tokens Muse com Pix.
Ele gera o Pix copia-e-cola + QR Code do pacote, e confirma a venda
dando o cargo **Cliente** e anunciando em **#vendas**.

> ⚠️ **Importante — confirmação manual:** o bot **gera o QR Code Pix,
> mas não consegue detectar sozinho que o pagamento caiu** só com a
> chave Pix. Não existe notificação automática do banco para a chave.
> O fluxo é: cliente paga → envia o comprovante no ticket → a equipe
> confere o extrato e usa `/confirmar-pagamento`. Confirmação
> automática só seria possível com um gateway de pagamento
> (ex.: Mercado Pago) com webhook.

## O que o bot faz

| Comando | Quem usa | O que acontece |
|---|---|---|
| `/pix pacote:<1, 5, 10 ou 30 bilhões>` | Cliente ou equipe, dentro do ticket | Responde no canal com o pacote, o valor, o Pix copia-e-cola em bloco de código e o QR Code em PNG. Cada uso gera um **txid único**, que identifica a venda no extrato. |
| `/confirmar-pagamento usuario:<@pessoa> pacote:<...>` | Só **Dono** ou **Suporte DGPerim** | Dá o cargo **Cliente** à pessoa, posta em #vendas marcando ela (`🎉 @pessoa comprou X bilhões de tokens — R$ Y`) e confirma no ticket. |
| `/precos` | Qualquer um | Mostra a tabela de preços dos tokens Muse. |

### Preços DGPerim

| Pacote | Preço DGPerim | Preço oficial |
|---|---:|---:|
| 1 bilhão de tokens | R$ 54,00 | R$ 108,00 |
| 5 bilhões de tokens | R$ 134,50 | R$ 269,00 |
| 10 bilhões de tokens | R$ 269,00 | R$ 538,00 |
| 30 bilhões de tokens | R$ 727,50 | R$ 1.455,00 |

Mesmo crédito oficial da Muse, direto na conta do cliente.

## Arquivos

- `bot.py` — bot em discord.py 2.x, slash commands, permissões e anúncios.
- `pix.py` — payload Pix BR Code (EMV) com CRC16, txid único e QR Code.
- `requirements.txt` — dependências Python.
- `.env.example` — modelo de configuração (com placeholders).
- `.env` — **configuração real, já com a chave Pix fornecida. Nunca compartilhe nem suba para o GitHub.**
- `.gitignore` — impede que o `.env` vá para o Git.

## 1. Criar o bot no Discord Developer Portal

1. Acesse https://discord.com/developers/applications → **New Application** → nome: `DGPerim Bot`.
2. Em **Bot** → **Reset Token** → copie o token e cole em `DISCORD_TOKEN` no `.env`.
3. Na mesma página **Bot**, em **Privileged Gateway Intents**, ative:
   - ✅ **Server Members Intent** (necessário para dar o cargo Cliente)
   - ✅ **Message Content Intent**
   - Salve as alterações.
4. Em **OAuth2 → URL Generator**, marque os escopos:
   - ✅ `bot`
   - ✅ `applications.commands`
   - Permissões do bot: **Send Messages**, **Attach Files**, **Embed Links**, **Manage Roles**, **Read Message History**, **Use Slash Commands**.
5. Abra a URL gerada, escolha o servidor **DGPerim | Sites & Sistemas** e autorize.

> O cargo do bot precisa estar **acima do cargo Cliente** na lista de
> cargos do servidor (Configurações do Servidor → Cargos), senão ele
> não consegue dar o cargo. Arraste o cargo do bot para cima do Cliente.

## 2. Copiar os IDs do servidor

Ative o Modo Desenvolvedor no Discord: **Configurações → Avançado → Modo Desenvolvedor**.

Depois, clique com o botão direito e **Copiar ID**:
- No servidor → `GUILD_ID`
- No canal #vendas → `VENDAS_CHANNEL_ID`
- No cargo Cliente → `CLIENTE_ROLE_ID`
- No cargo Suporte DGPerim → `SUPORTE_ROLE_ID`
- No cargo Dono → `DONO_ROLE_ID`

Cole todos no `.env`. Sem esses IDs o `/confirmar-pagamento` avisa
que falta configuração e não executa — o bot nunca adivinha IDs.

## 3. Rodar localmente (teste)

```bash
cd bot-compras
python3 -m venv .venv
source .venv/bin/activate   # no Windows: .venv\Scripts\activate
pip install -r requirements.txt
python bot.py
```

Se aparecer `Bot online como DGPerim Bot`, está funcionando.
No Discord, digite `/` no ticket e os comandos `/pix`, `/precos` e
`/confirmar-pagamento` devem aparecer.

## 4. Hospedar no Render (para ficar online 24h)

O bot precisa de um computador ligado o tempo todo — o Render tem
plano gratuito para isso:

1. Suba este código para um repositório no GitHub (**sem o `.env`**).
2. Em https://dashboard.render.com → **New → Background Worker**.
3. Conecte o repositório, ambiente **Python**.
4. **Build Command:** `pip install -r requirements.txt`
5. **Start Command:** `python bot.py`
6. Em **Environment Variables**, crie as mesmas variáveis do `.env`
   (`DISCORD_TOKEN`, `GUILD_ID`, `PIX_KEY`, `PIX_MERCHANT_NAME`,
   `PIX_MERCHANT_CITY`, `VENDAS_CHANNEL_ID`, `CLIENTE_ROLE_ID`,
   `SUPORTE_ROLE_ID`, `DONO_ROLE_ID`).
7. **Create Background Worker** e confira os logs: `Bot online como ...`

Alternativa gratuita: um **Web Service** no Render também funciona,
mas o Background Worker é o tipo certo para bot (não precisa de porta).

## Fluxo de venda (como usar no dia a dia)

1. Cliente abre ticket em #abrir-ticket (botão “Tokens Muse”).
2. No ticket, alguém (cliente ou equipe) usa `/pix pacote: 5 bilhões`.
3. O bot responde com o valor (R$ 134,50), o copia-e-cola e o QR Code.
4. Cliente paga o valor exato e manda o comprovante no ticket.
5. A equipe confere o valor + txid no extrato e usa
   `/confirmar-pagamento usuario:@cliente pacote: 5 bilhões`.
6. O cliente ganha o cargo **Cliente** e a venda é anunciada em #vendas.
7. A equipe entrega os tokens na conta do cliente e fecha o ticket.
