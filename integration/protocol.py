# ------------------ MAP ------------------

REQUEST_ROUTE = "REQUEST_ROUTE"
INFORM_ROUTE = "INFORM_ROUTE"

# ------------------ TRANSPORT ------------------

REQUEST_TRANSPORT = "REQUEST_TRANSPORT"
CFP = "CFP"

PROPOSE = "PROPOSE"

ACCEPT_PROPOSAL = "ACCEPT_PROPOSAL"
REJECT_PROPOSAL = "REJECT_PROPOSAL"

# ------------------ BUS ------------------

CHECK_CAPACITY = "CHECK_CAPACITY"

BUS_AVAILABLE = "BUS_AVAILABLE"
BUS_FULL = "BUS_FULL"

# ------------------ UI ------------------

POSITION_UPDATE = "POSITION_UPDATE"
PASSENGER_STATS = "PASSENGER_STATS"

# ------------------ SIMULATION ------------------

SEND_SATISFACTION = "SEND_SATISFACTION"

# ------------------ UI -> COORDINATOR ------------------
# A interface envia este performativo no arranque com {"num_passengers": N}

START_SIMULATION = "START_SIMULATION"

# ------------------ PASSENGER -> VEHICLE COORDINATOR ------------------
# O passageiro envia para o VehicleCoordinator; este reencaminha CFPs e
# agrega as propostas antes de as devolver ao passageiro.

VEHICLE_REQUEST = "VEHICLE_REQUEST"       # passageiro -> VehicleCoordinator
VEHICLE_PROPOSALS = "VEHICLE_PROPOSALS"   # VehicleCoordinator -> passageiro
