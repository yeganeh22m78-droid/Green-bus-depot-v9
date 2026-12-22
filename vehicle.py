"""Simulates an electric city bus driving one round of its route.

Every second the simulation asks: how hard must the motor push to follow the
route, and how much energy does that take from the battery? The forces are

    rolling resistance   tyres on the road, grows with weight
    air resistance       grows with the square of the speed
    acceleration         only when the speed changes

Heating is separate. It uses power even when the bus stands still, which is
why winter matters so much in slow city traffic.
"""

from dataclasses import dataclass

GRAVITY = 9.81            # m/s2
AIR_DENSITY_0C = 1.29     # kg/m3 at 0 degrees Celsius

# Mass: the 12-metre bus measured in Tampere. Motor: VDL Citea LLE-115
# Electric, the model used in Lahti. Other values are typical assumptions.
EMPTY_MASS = 14_000       # kg
PASSENGER_MASS = 70       # kg
ROLLING_COEFFICIENT = 0.008
DRAG_AREA = 5.5           # drag coefficient x front area, m2
MOTOR_KW = 153            # most power the motor gives or brakes with
DRIVE_EFFICIENCY = 0.88   # battery to wheels
REGEN_EFFICIENCY = 0.60   # wheels back to battery when braking

ACCELERATION = 1.0        # m/s2, comfortable for standing passengers
BRAKING = 1.0             # m/s2
STOP_SECONDS = 20         # time at each bus stop

BASE_LOAD_KW = 3          # lights, doors, computers, air compressor
HEATING_BELOW = 15        # degrees Celsius
COOLING_ABOVE = 22
HEATING_KW_PER_DEGREE = 1.0   # chosen to match the Tampere measurements
COOLING_KW_PER_DEGREE = 0.4


@dataclass(frozen=True)
class Route:
    length_km: float
    stops: int
    top_speed_kmh: float

    def __post_init__(self):
        if not 1 <= self.length_km <= 300:
            raise ValueError("The route must be 1 to 300 km long")
        if not 1 <= self.stops <= self.length_km * 5:
            raise ValueError("Use at least 1 stop, and at most 5 per km")
        if not 20 <= self.top_speed_kmh <= 100:
            raise ValueError("Top speed must be 20 to 100 km/h")


@dataclass(frozen=True)
class Trip:
    """What happened, second by second."""
    distance_m: list
    speed_kmh: list
    power_kw: list        # battery power, negative when it charges
    used_kwh: list        # energy used since the start

    @property
    def kwh_per_km(self):
        return self.used_kwh[-1] / (self.distance_m[-1] / 1000)


def comfort_kw(temperature):
    """Power for heating or cooling the bus."""
    if temperature < HEATING_BELOW:
        return (HEATING_BELOW - temperature) * HEATING_KW_PER_DEGREE
    if temperature > COOLING_ABOVE:
        return (temperature - COOLING_ABOVE) * COOLING_KW_PER_DEGREE
    return 0.0


def measured_kwh_per_km(temperature):
    """Average use of real electric buses in Tampere, at this temperature.

    The formula is a curve fitted to about 500,000 km of driving:
    Vehvilainen et al. 2022, Applied Sciences 12(6), 2762, equation 1.
    """
    t = temperature
    if t < 0:
        return 1.6 - 0.04 * t
    return 5.4e-5 * t ** 3 - 2.7e-4 * t ** 2 - 0.05 * t + 1.6


def battery_kw(wheel_kw):
    """Convert power at the wheels to power at the battery."""
    if wheel_kw >= 0:
        return wheel_kw / DRIVE_EFFICIENCY
    # The motor can only recover part of the braking. Friction does the rest.
    return max(wheel_kw, -MOTOR_KW) * REGEN_EFFICIENCY


def drive(route, temperature, passengers):
    """Drive a route with equal distances between the stops."""
    leg = route.length_km * 1000 / route.stops
    return drive_legs([leg] * route.stops, route.top_speed_kmh, temperature,
                      passengers)


def drive_legs(legs, top_speed_kmh, temperature, passengers):
    """Drive from stop to stop and return the Trip. Legs are in metres."""
    if not -40 <= temperature <= 40:
        raise ValueError("Temperature must be -40 to 40 degrees")
    if not 0 <= passengers <= 100:
        raise ValueError("Passengers must be 0 to 100")

    mass = EMPTY_MASS + passengers * PASSENGER_MASS
    air_density = AIR_DENSITY_0C * 273 / (273 + temperature)  # cold is denser
    rolling = mass * GRAVITY * ROLLING_COEFFICIENT
    always_on_kw = BASE_LOAD_KW + comfort_kw(temperature)
    top_speed = top_speed_kmh / 3.6

    distance, speed, energy = 0.0, 0.0, 0.0
    trip = Trip([0.0], [0.0], [always_on_kw], [0.0])

    def record(power):
        nonlocal energy
        energy += power / 3600        # one second is 1/3600 hour
        trip.distance_m.append(distance)
        trip.speed_kmh.append(speed * 3.6)
        trip.power_kw.append(power)
        trip.used_kwh.append(energy)

    target = 0.0
    for leg in legs:
        target += leg
        while target - distance > 0.5:
            left = target - distance
            resistance = rolling + 0.5 * air_density * DRAG_AREA * speed ** 2
            # Speed from which the bus can still stop in time.
            safe_speed = (2 * BRAKING * left) ** 0.5
            # The motor limits the acceleration at higher speed.
            strongest = MOTOR_KW * 1000 / max(speed, 1.0) - resistance
            faster = speed + min(ACCELERATION, strongest / mass)
            new_speed = max(min(faster, top_speed, safe_speed),
                            speed - 1.2 * BRAKING, 0.5)

            average = (speed + new_speed) / 2
            force = mass * (new_speed - speed) + resistance
            distance = min(distance + average, target)
            speed = new_speed
            record(battery_kw(force * average / 1000) + always_on_kw)

        distance, speed = target, 0.0
        for _ in range(STOP_SECONDS):
            record(always_on_kw)
    return trip


def soc_after_day(start_soc, battery_kwh, trip, rounds):
    """Battery level (%) after a day of rounds. Below 0 means it ran empty."""
    return start_soc - trip.used_kwh[-1] * rounds / battery_kwh * 100
