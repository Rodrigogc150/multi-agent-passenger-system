"""
CoordinatorAgent.py  —  versão de INTEGRAÇÃO
---------------------------------------------
Apenas este ficheiro e o PassengerAgent.py são necessários.
Todos os dummy agents foram removidos.

JIDs externos (rede do grupo)
──────────────────────────────
  agenteprincipalG1@<XMPP_HOST>   – Agente principal / mapas  (grupo 1)
  va@<XMPP_HOST>                  – Veículos autónomos         (grupo VA)
  ui@<XMPP_HOST>                  – Interface                  (UI)

JIDs locais (este grupo)
────────────────────────
  passageiros@<XMPP_HOST>         – CoordinatorAgent
  vehicle_coordinator@<XMPP_HOST> – VehicleCoordinatorAgent
    (endereço interno; não exposto a outros grupos)

Fluxo de mensagens
──────────────────
  UI  →  START_SIMULATION {"num_passengers": N}  →  CoordinatorAgent
  CoordinatorAgent  →  cria N PassengerAgents

  PassengerAgent  →  REQUEST_ROUTE  →  agenteprincipalG1
  agenteprincipalG1  →  INFORM_ROUTE  →  PassengerAgent

  PassengerAgent  →  VEHICLE_REQUEST  →  VehicleCoordinatorAgent
  VehicleCoordinatorAgent  →  CFP  →  va
  va  →  PROPOSE (uma por veículo disponível)  →  VehicleCoordinatorAgent
  VehicleCoordinatorAgent  →  VEHICLE_PROPOSALS  →  PassengerAgent

  PassengerAgent  →  ACCEPT_PROPOSAL / REJECT_PROPOSAL  →  va
  PassengerAgent  →  POSITION_UPDATE (durante viagem)   →  UI
  PassengerAgent  →  SEND_SATISFACTION (no fim)         →  UI
"""

import asyncio
import json
import os

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message

from protocol import (
    CFP, PROPOSE,
    POSITION_UPDATE, SEND_SATISFACTION,
    START_SIMULATION, VEHICLE_REQUEST, VEHICLE_PROPOSALS,
)

# ── Endereços externos ─────────────────────────────────────────────────────────
# XMPP server shared by all groups (set XMPP_HOST; defaults to a local server)
XMPP_HOST = os.environ.get("XMPP_HOST", "localhost")

MAP_AGENT           = f"agenteprincipalG1@{XMPP_HOST}"
VEHICLE_AGENT       = f"va@{XMPP_HOST}"
UI_AGENT            = f"ui@{XMPP_HOST}"

# ── Endereços locais ───────────────────────────────────────────────────────────
COORDINATOR_JID         = f"passageiros@{XMPP_HOST}"
VEHICLE_COORDINATOR_JID = f"vehicle_coordinator@{XMPP_HOST}"


# ══════════════════════════════════════════════════════════════════════════════
# CoordinatorAgent  —  ponto de entrada do grupo de passageiros
# ══════════════════════════════════════════════════════════════════════════════

class CoordinatorAgent(Agent):
    """
    Aguarda START_SIMULATION da UI e cria os PassengerAgents,
    injetando-lhes os endereços corretos da rede de integração.
    """

    class CoordinatorBehaviour(CyclicBehaviour):

        async def run(self):
            msg = await self.receive(timeout=1)
            if not msg:
                return

            performative = msg.get_metadata("performative")

            if performative == START_SIMULATION:
                data = json.loads(msg.body)
                num_passengers = int(data.get("num_passengers", 1))
                print(f"[COORDINATOR] START_SIMULATION — {num_passengers} passenger(s)")
                await self.agent.spawn_passengers(num_passengers)

            else:
                print(f"[COORDINATOR] Unexpected performative: {performative}")

    async def spawn_passengers(self, num_passengers: int):
        from PassengerAgent import PassengerAgent

        self.passengers = []
        for i in range(num_passengers):
            p = PassengerAgent(
                f"passenger{i}@{XMPP_HOST}",
                "password",
                verify_security=False,
            )
            # Endereços da rede real injetados aqui
            p.map_agent           = MAP_AGENT
            p.vehicle_coordinator = VEHICLE_COORDINATOR_JID
            p.ui_agent            = UI_AGENT

            self.passengers.append(p)
            await p.start(auto_register=True)
            print(f"[COORDINATOR] Passenger {i} started")

    async def setup(self):
        print("[COORDINATOR] Agent STARTED!")
        self.passengers = []
        self.add_behaviour(self.CoordinatorBehaviour())


# ══════════════════════════════════════════════════════════════════════════════
# VehicleCoordinatorAgent  —  mediador com o grupo de veículos autónomos
# ══════════════════════════════════════════════════════════════════════════════

class VehicleCoordinatorAgent(Agent):
    """
    Recebe VEHICLE_REQUEST de um PassengerAgent, envia CFP para va@...,
    agrega todas as propostas que chegarem e devolve VEHICLE_PROPOSALS
    ao passageiro após timeout de 3 s (ou assim que não chegarem mais).

    O agente va@... responde com uma PROPOSE por veículo disponível;
    o timeout garante que o passageiro não espera indefinidamente se
    algum veículo não responder.
    """

    class VehicleCoordBehaviour(CyclicBehaviour):

        async def run(self):
            msg = await self.receive(timeout=1)
            if not msg:
                await self._check_timeouts()
                return

            performative = msg.get_metadata("performative")

            # ------------------------------------------------------------------
            # VEHICLE_REQUEST — passageiro pede propostas de transporte
            # ------------------------------------------------------------------
            if performative == VEHICLE_REQUEST:
                data       = json.loads(msg.body)
                request_id = data["request_id"]

                self.agent.pending[request_id] = {
                    "passenger":  str(msg.sender),
                    "proposals":  [],
                    "start_time": asyncio.get_event_loop().time(),
                    "sent":       False,
                }

                print(f"[VEHICLE COORDINATOR] New request {request_id} from {msg.sender}")

                cfp = Message(to=VEHICLE_AGENT)
                cfp.set_metadata("performative", CFP)
                cfp.body = json.dumps(data)
                await self.send(cfp)
                print(f"[VEHICLE COORDINATOR] CFP → {VEHICLE_AGENT}")

            # ------------------------------------------------------------------
            # PROPOSE — uma proposta de um veículo disponível
            # ------------------------------------------------------------------
            elif performative == PROPOSE:
                proposal   = json.loads(msg.body)
                request_id = proposal.get("request_id")

                if request_id not in self.agent.pending:
                    return

                entry = self.agent.pending[request_id]
                if entry["sent"]:
                    return

                entry["proposals"].append(proposal)
                print(f"[VEHICLE COORDINATOR] Proposal #{len(entry['proposals'])} "
                      f"received for {request_id} from {msg.sender}")

            else:
                print(f"[VEHICLE COORDINATOR] Unexpected performative: {performative}")

        async def _check_timeouts(self):
            """Envia as propostas recolhidas após 3 s sem novas respostas."""
            now = asyncio.get_event_loop().time()
            for request_id, entry in list(self.agent.pending.items()):
                if entry["sent"]:
                    continue
                if now - entry["start_time"] >= 3:
                    print(f"[VEHICLE COORDINATOR] Timeout for {request_id} "
                          f"— {len(entry['proposals'])} proposal(s) collected")
                    await self._send_proposals(request_id)

        async def _send_proposals(self, request_id: str):
            entry = self.agent.pending[request_id]
            if entry["sent"]:
                return
            entry["sent"] = True

            reply = Message(to=entry["passenger"])
            reply.set_metadata("performative", VEHICLE_PROPOSALS)
            reply.body = json.dumps({
                "request_id": request_id,
                "proposals":  entry["proposals"],
            })
            await self.send(reply)
            print(f"[VEHICLE COORDINATOR] VEHICLE_PROPOSALS → {entry['passenger']}")

    async def setup(self):
        print("[VEHICLE COORDINATOR] Agent STARTED!")
        self.pending = {}
        self.add_behaviour(self.VehicleCoordBehaviour())
