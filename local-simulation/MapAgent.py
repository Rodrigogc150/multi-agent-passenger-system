from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message

import json
import random
import asyncio

from protocol import *

class MapAgent(Agent):

    class MapBehaviour(CyclicBehaviour):
        async def run(self):
            await asyncio.sleep(1)

            msg = await self.receive(timeout=10)

            if msg:
                performative = msg.get_metadata("performative")

                # 🔹 Caso 1: Pedido de rota
                if performative == REQUEST_ROUTE:
                    print(f"[MAP] Route request recieved from {msg.sender}")

                    # Exemplo: extrair dados
                    data = json.loads(msg.body)

                    x_origin = data["x_origin"]
                    y_origin = data["y_origin"]
                    x_destination = data["x_destination"]
                    y_destination = data["y_destination"]

                    #Manhattan distance
                    distance = abs(x_origin - x_destination) + abs(y_origin - y_destination)

                    #Estimated travel time
                    AVG_SPEED = 2
                    travel_time = distance / AVG_SPEED

                    # Criar resposta
                    reply = Message(to=str(msg.sender))
                    reply.set_metadata("performative", "INFORM_ROUTE")
                    reply.body = json.dumps({
                        "distance": distance,
                        "travel_time": travel_time,
                        "path": [
                            [x_origin, y_origin],
                            [x_destination, y_destination]
                        ]
                    })

                    await self.send(reply)
                    print(f"[MAP] Sent route to {msg.sender}")
                else:
                    print(f"[MAP] Unknown performative: {performative}")

    async def setup(self):
        print("[MAP] Agent STARTED!")
        self.add_behaviour(self.MapBehaviour())