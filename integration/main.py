"""
main.py  —  versão de INTEGRAÇÃO
---------------------------------
Arranca apenas os agentes do grupo de passageiros.
Os agentes dos outros grupos (mapa, veículos, UI) correm nas suas máquinas.

Pré-requisito: servidor XMPP acessível em $XMPP_HOST com as contas
  passageiros@$XMPP_HOST  e  vehicle_coordinator@$XMPP_HOST  registadas.
"""

import asyncio

from CoordinatorAgent import (
    CoordinatorAgent,
    VehicleCoordinatorAgent,
    COORDINATOR_JID,
    VEHICLE_COORDINATOR_JID,
)


async def main():
    vehicle_coord = VehicleCoordinatorAgent(
        VEHICLE_COORDINATOR_JID, "password", verify_security=False
    )
    coordinator = CoordinatorAgent(
        COORDINATOR_JID, "password", verify_security=False
    )

    await vehicle_coord.start(auto_register=True)
    await coordinator.start(auto_register=True)

    print("[MAIN] Agents running — waiting for START_SIMULATION from UI...")

    # Aguardar todos os passageiros terminarem
    while True:
        await asyncio.sleep(1)
        passengers = coordinator.passengers
        if passengers and all(p.finished for p in passengers):
            break

    print("[MAIN] All passengers finished. Shutting down...")
    for p in coordinator.passengers:
        await p.stop()
    await coordinator.stop()
    await vehicle_coord.stop()
    print("[MAIN] Done.")


if __name__ == "__main__":
    asyncio.run(main())
