from spade.agent import Agent
from spade.behaviour import CyclicBehaviour, OneShotBehaviour
from spade.message import Message

import json
import random
import asyncio

PASSENGER_AGENT = "passenger@localhost"

class SimulationAgent(Agent):

    class SimulationBehaviour(CyclicBehaviour):

        async def run(self):
            await asyncio.sleep(5)

            msg = await self.receive(timeout=10)

            if msg:
                performative = msg.get_metadata("performative")

                if performative == "SEND_SATISFACTION":
                    
                    data = json.loads(msg.body)

                    expected_time = data["expected_time"]
                    travel_time = data["travel_time"]
                    comfort = data["comfort"]
                    satisfaction = data["satisfaction"]

                    print(f"[SIMULATION] Expected time: {expected_time}")
                    print(f"[SIMULATION] Travel time: {travel_time}")
                    print(f"[SIMULATION] Comfort: {comfort:.2f}")
                    print(f"[SIMULATION] Satisfaction: {satisfaction:.2f}")

                else:    
                    print(f"[SIMULATION] Unknown performative: {performative}")

    async def setup(self):
        print("[SIMULATION] Agent STARTED!")

        self.add_behaviour(self.SimulationBehaviour())