import math
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from shipments.ml.features import distance_km
from shipments.models import CargoCategory, RouteDisruption, RouteOption

CATEGORIES = [
    dict(slug='agri-grains', name='Agricultural products and grains', ml='bulk', unit='bags', mult='1.00',
         summary='Rice, wheat, pulses, sugar, fertiliser and other farm produce, usually in bags.',
         examples='Rice, wheat, sugar, pulses, fertiliser', notes='Keep dry. Covered wagons recommended.',
         qhelp='For example, 100 bags. Then enter the total weight of all bags below, such as 5 tonnes.',
         volume=False, options=['Keep dry (covered wagon)', 'Fumigation required', 'Handle bags with care']),
    dict(slug='coal-minerals', name='Coal, minerals and raw materials', ml='bulk', unit='loads', mult='0.85',
         summary='Loose heavy material carried in open wagons.',
         examples='Coal, iron ore, limestone, bauxite', notes='Dust control may be needed.',
         qhelp='Number of wagon or truck loads. If you are unsure, enter 1 and give the total weight.',
         volume=False, options=['Cover load with tarpaulin', 'Dust control needed']),
    dict(slug='construction', name='Cement, sand and construction materials', ml='bulk', unit='bags or loads', mult='0.90',
         summary='Building material, bagged or loose.',
         examples='Cement, sand, gravel, bricks, tiles', notes='Cement must stay dry.',
         qhelp='For example, 400 bags of cement. Then enter their combined weight.',
         volume=False, options=['Keep dry (covered wagon)', 'Loose (unbagged) loading']),
    dict(slug='steel-metal', name='Steel, iron and metal products', ml='general', unit='bundles or coils', mult='1.10',
         summary='Heavy metal goods that need strong lifting equipment.',
         examples='Steel coils, rods, pipes, sheets, scrap metal', notes='Heavy-lift handling at terminals.',
         qhelp='For example, 20 coils. Then enter the total weight of all coils.',
         volume=True, options=['Rust protection needed', 'Heavy-lift handling']),
    dict(slug='machinery', name='Industrial machinery and equipment', ml='fragile', unit='machines or crates', mult='1.40',
         summary='Factory machines, generators and equipment that can be damaged by rough handling.',
         examples='Generators, turbines, presses, transformers', notes='Crane loading and secure lashing.',
         qhelp='Count each machine or crate separately. Enter the total weight of everything.',
         volume=True, options=['Crane loading required', 'Shock-sensitive', 'Keep upright']),
    dict(slug='vehicles', name='Vehicles and automobile components', ml='fragile', unit='vehicles or crates', mult='1.50',
         summary='New or used vehicles and spare parts.',
         examples='Cars, tractors, two-wheelers, engines, tyres', notes='Ramp loading for vehicles.',
         qhelp='For example, 12 cars. Enter the total weight of all vehicles.',
         volume=False, options=['Ramp loading', 'Covered transport']),
    dict(slug='containers', name='Containers and packaged commercial goods', ml='general', unit='containers or cartons', mult='1.20',
         summary='Sealed shipping containers or boxed goods ready for sale.',
         examples='20 ft or 40 ft containers, appliances, textiles, packaged food',
         notes='Container terminals only.',
         qhelp='For example, 2 containers weighing 18 tonnes in total.',
         volume=True, options=['Container is sealed', 'Port or inland depot pickup needed']),
    dict(slug='perishable', name='Perishable goods needing special handling', ml='perishable', unit='crates', mult='1.80',
         summary='Food and medicine that spoil quickly and need fast, careful handling.',
         examples='Fruit, vegetables, fish, dairy, medicines', notes='Temperature control and fast delivery.',
         qhelp='For example, 300 crates. Then enter the total weight.',
         volume=False, options=['Temperature controlled (refrigerated)', 'Ventilated wagon', 'Deliver quickly after arrival']),
    dict(slug='chemicals', name='Chemicals and hazardous goods', ml='hazardous', unit='drums or tanks', mult='2.00',
         summary='Flammable, corrosive or otherwise dangerous goods. Strict safety rules apply.',
         examples='Industrial chemicals, paints, fuel, gas cylinders',
         notes='Accepted only on selected services after safety review.',
         qhelp='For example, 40 drums. Enter total weight including the containers.',
         volume=False, options=['Safety data sheet available', 'Tank wagon required']),
    dict(slug='other', name='Something else', ml='general', unit='packages', mult='1.30',
         summary='Anything not listed. Describe it and an administrator will check it is suitable.',
         examples='Furniture, paper rolls, mixed loads', notes='Needs a clear description.',
         qhelp='Count the separate items or packages. Then enter the total weight.',
         volume=True, options=['Fragile', 'Needs special equipment']),
]

# (origin, destination, intermediate stops)
CORRIDORS = [
    ('Kochi', 'Chennai', ['Coimbatore', 'Salem']),
    ('Kochi', 'Bangalore', ['Coimbatore', 'Salem']),
    ('Kochi', 'Mumbai', ['Mangaluru', 'Madgaon']),
    ('Chennai', 'Bangalore', ['Katpadi']),
    ('Chennai', 'Hyderabad', ['Nellore', 'Vijayawada']),
    ('Bangalore', 'Hyderabad', ['Dharmavaram', 'Kurnool']),
    ('Mumbai', 'Pune', []),
    ('Mumbai', 'Delhi', ['Vadodara', 'Kota']),
    ('Delhi', 'Kolkata', ['Kanpur', 'Patna']),
    ('Pune', 'Hyderabad', ['Solapur']),
]

SERVICES = {
    'express': dict(label='Express', speed=42, handling=6, tkm=2.9, fixed=2500, cap=250, delay=(2.0, 400),
                    not_slugs=['coal-minerals', 'construction', 'chemicals'],
                    restrictions='Containers, covered wagons and refrigerated wagons only\nNo hazardous goods or loose bulk'),
    'standard': dict(label='Standard', speed=30, handling=10, tkm=1.9, fixed=1500, cap=600, delay=(5.0, 200),
                     not_slugs=['perishable'],
                     restrictions='Slower, with more stops\nPerishable goods are not carried\nHazardous goods need safety approval'),
}


class Command(BaseCommand):
    help = 'Load cargo categories and sample freight services (clearly marked as simulated)'

    def handle(self, *args, **options):
        cats = {}
        for i, c in enumerate(CATEGORIES):
            obj, _ = CargoCategory.objects.update_or_create(slug=c['slug'], defaults=dict(
                name=c['name'], summary=c['summary'], examples=c['examples'], handling_notes=c['notes'],
                ml_cargo_type=c['ml'], quantity_unit=c['unit'], quantity_help=c['qhelp'],
                show_volume=c['volume'], handling_options=c['options'], rate_multiplier=c['mult'],
                sort_order=i, is_active=True))
            cats[c['slug']] = obj

        made = 0
        for origin, dest, via in CORRIDORS:
            for a, b, stops in ((origin, dest, via), (dest, origin, via[::-1])):
                dist = distance_km(a, b)
                for key, s in SERVICES.items():
                    hours = math.ceil(dist / s['speed'] + s['handling'])
                    delay = round(s['delay'][0] + dist / s['delay'][1], 1)
                    route, _ = RouteOption.objects.update_or_create(
                        name=f"{a} to {b} {s['label']} Freight",
                        defaults=dict(service_type=key, origin=a, destination=b, via=', '.join(stops),
                                      transfer_stops=(stops[-1] if key == 'standard' and len(stops) >= 2 else ''),
                                      distance_km=dist, transit_hours=hours, avg_delay_hours=delay,
                                      rate_per_tonne=round(dist * s['tkm'], 2), fixed_charge=s['fixed'],
                                      weekly_capacity_tonnes=s['cap'], max_weight_tonnes=60,
                                      restrictions=s['restrictions'], is_active=True, is_simulated=True))
                    allowed = [o for slug, o in cats.items() if slug not in s['not_slugs']]
                    route.allowed_categories.set(allowed)
                    made += 1

        today = timezone.localdate()
        for name in ('Mumbai to Delhi Standard Freight', 'Delhi to Mumbai Standard Freight'):
            route = RouteOption.objects.get(name=name)
            RouteDisruption.objects.get_or_create(
                route=route, title='Track maintenance block (sample)',
                defaults=dict(reason='Planned maintenance on the Kota section. Sample data.',
                              start_date=today + timedelta(days=10), end_date=today + timedelta(days=14)))
        self.stdout.write(f'{len(cats)} cargo categories and {made} sample services ready. '
                          'All services are simulated data.')
