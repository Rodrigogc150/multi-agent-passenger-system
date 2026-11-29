import random
import json

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message

from protocol import *


class BusAgent(Agent):

    async def setup(self):

        print("[BUS] Agent STARTED!")

        self.capacity = 20
        self.current_passengers = 0

        self.x = random.randint(0, 31)
        self.y = random.randint(0, 31)

        self.add_behaviour(self.BusBehaviour())

    class BusBehaviour(CyclicBehaviour):

        async def run(self):

            msg = await self.receive(timeout=1)

            if not msg:
                return

            performative = msg.get_metadata("performative")

            # ==================================================
            # CHECK CAPACITY
            # ==================================================

            if performative == CHECK_CAPACITY:

                reply = Message(to=str(msg.sender))

                if self.agent.current_passengers < self.agent.capacity:

                    reply.set_metadata(
                        "performative",
                        BUS_AVAILABLE
                    )

                else:

                    reply.set_metadata(
                        "performative",
                        BUS_FULL
                    )

                await self.send(reply)

            # ==================================================
            # CFP
            # ==================================================

            elif performative == CFP:

                data = json.loads(msg.body)

                request_id = data["request_id"]

                ox = data["x_origin"]
                oy = data["y_origin"]

                dx = data["x_destination"]
                dy = data["y_destination"]

                distance = abs(ox - dx) + abs(oy - dy)

                cost = 1 + distance * 0.2

                proposal = {
                    "request_id": request_id,
                    "vehicle": str(self.agent.jid),
                    "vehicle_type": "bus",
                    "cost": round(cost, 2),
                    "eta": distance,
                    "available_seats":
                        self.agent.capacity
                        - self.agent.current_passengers
                }

                reply = Message(to=str(msg.sender))

                reply.set_metadata("performative", PROPOSE)

                reply.body = json.dumps(proposal)

                await self.send(reply)

            # ==================================================
            # ACCEPT
            # ==================================================

            elif performative == ACCEPT_PROPOSAL:

                self.agent.current_passengers += 1

                print("[BUS] Passenger added")