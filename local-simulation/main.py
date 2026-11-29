"""
main.py
-------
Ponto de entrada da simulação local.

Para a integração final, apenas o CoordinatorAgent e o PassengerAgent
precisam de ser exportados para o sistema do grupo. Os dummy agents
ficam aqui apenas para simulação.
"""

import asyncio
import json

from spade.message import Message

from CoordinatorAgent import (
    CoordinatorAgent,
    VehicleCoordinatorAgent,
    _DummyMapAgent,
    _DummySimulationAgent,
    _DummyTaxiAgent,
    _DummyUberAgent,
    _DummyBusAgent,
)
from protocol import START_SIMULATION


async def main():
    num_passengers = int(input("How many passengers do you wish to generate? "))

    # --- Infraestrutura (dummy agents para simulação local) ---
    map_agent  = _DummyMapAgent("map@localhost",       "password", verify_security=False)
    sim_agent  = _DummySimulationAgent("sim@localhost","password", verify_security=False)
    taxi       = _DummyTaxiAgent("taxi@localhost",     "password", verify_security=False)
    uber       = _DummyUberAgent("uber@localhost",     "password", verify_security=False)
    bus        = _DummyBusAgent("bus@localhost",       "password", verify_security=False)

    # --- Coordenadores ---
    vehicle_coord = VehicleCoordinatorAgent(
        "vehicle_coordinator@localhost", "password", verify_security=False
    )
    coordinator = CoordinatorAgent(
        "passenger_coordinator@localhost", "password", verify_security=False
    )

    # Arrancar por ordem: infraestrutura → coordenadores
    await map_agent.start(auto_register=True)
    await sim_agent.start(auto_register=True)
    await taxi.start(auto_register=True)
    await uber.start(auto_register=True)
    await bus.start(auto_register=True)
    await vehicle_coord.start(auto_register=True)
    await coordinator.start(auto_register=True)

    # Dar tempo aos agentes para ficarem prontos
    await asyncio.sleep(2)

    # Simular mensagem da UI com número de passageiros
    # (na integração real, esta mensagem vem do agente da interface)
    trigger = Message(
        to="passenger_coordinator@localhost",
        sender="sim@localhost",
    )
    trigger.set_metadata("performative", START_SIMULATION)
    trigger.body = json.dumps({"num_passengers": num_passengers})

    # Enviar via behaviour temporário do sim_agent
    class _SendBehaviour(object):
        pass

    # Usar o sender do próprio coordinator para simplicidade de bootstrap
    await coordinator.behaviours[0].send(trigger)
    print(f"[MAIN] START_SIMULATION sent ({num_passengers} passenger(s))")

    # Aguardar todos os passageiros terminarem
    while True:
        await asyncio.sleep(1)
        passengers = coordinator.passengers
        if passengers and all(p.finished for p in passengers):
            break

    print("[MAIN] All passengers finished. Shutting down...")

    # Encerrar por ordem inversa
    for p in coordinator.passengers:
        await p.stop()
    await coordinator.stop()
    await vehicle_coord.stop()
    await bus.stop()
    await uber.stop()
    await taxi.stop()
    await sim_agent.stop()
    await map_agent.stop()

    print("[MAIN] Done.")


if __name__ == "__main__":
    asyncio.run(main())
