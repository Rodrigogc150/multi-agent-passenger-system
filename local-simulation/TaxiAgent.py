import random
import json
import asyncio

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message

from protocol import *


class TaxiAgent(Agent):

    async def setup(self):

        print("[TAXI] Agent STARTED!")

        self.available = True

        self.x = random.randint(0, 31)
        self.y = random.randint(0, 31)

        self.add_behaviour(self.HandleRequest())

    class HandleRequest(CyclicBehaviour):

        async def run(self):

            msg = await self.receive(timeout=1)

            if not msg:
                return

            performative = msg.get_metadata("performative")

            # ==================================================
            # CFP
            # ==================================================

            if performative == CFP:

                if not self.agent.available:
                    return

                data = json.loads(msg.body)

                request_id = data["request_id"]

                ox = data["x_origin"]
                oy = data["y_origin"]

                dx = data["x_destination"]
                dy = data["y_destination"]

                distance = abs(ox - dx) + abs(oy - dy)

                distance_to_passenger = (
                    abs(self.agent.x - ox)
                    + abs(self.agent.y - oy)
                )

                eta = distance_to_passenger

                cost = 5 + distance * 0.8

                proposal = {
                    "request_id": request_id,
                    "vehicle": str(self.agent.jid),
                    "vehicle_type": "taxi",
                    "cost": round(cost, 2),
                    "eta": eta
                }

                reply = Message(to=str(msg.sender))

                reply.set_metadata("performative", PROPOSE)

                reply.body = json.dumps(proposal)

                await self.send(reply)

                print(f"[TAXI] Proposal sent")

            # ==================================================
            # ACCEPT
            # ==================================================

            elif performative == ACCEPT_PROPOSAL:

                self.agent.available = False

                print("[TAXI] Proposal accepted")

            # ==================================================
            # REJECT
            # ==================================================

            elif performative == REJECT_PROPOSAL:

                print("[TAXI] Proposal rejected")