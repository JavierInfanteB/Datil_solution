"""Registro central de blueprints. Agregar un modulo nuevo = una linea aqui."""
from modules.activity import activity_bp
from modules.admin import admin_bp
from modules.audit_log import audit_log_bp
from auth.routes import auth_bp
from modules.catalogs import catalogs_bp
from modules.consultant import consultant_bp
from modules.history import history_bp
from modules.integrations import integrations_bp
from modules.ingestion import ingestion_bp
from modules.monitoring import monitoring_bp
from modules.notifications import notifications_bp
from modules.permissions import permissions_bp
from modules.plan import plan_bp
from modules.portfolio import portfolio_bp
from modules.portafolios import portafolios_bp
from modules.reconciliation import reconciliation_bp
from modules.risk import risk_bp
from modules.suitability import suitability_bp
from modules.tablero import tablero_bp
from modules.trading import trading_bp
from modules.users import users_bp
from modules.valuation import valuation_bp
from modules.agent import agent_bp
from seguridad import seguridad_bp


def register_routes(app):
    app.register_blueprint(auth_bp)
    app.register_blueprint(seguridad_bp)
    app.register_blueprint(portfolio_bp)
    app.register_blueprint(portafolios_bp)
    app.register_blueprint(trading_bp)
    app.register_blueprint(history_bp)
    app.register_blueprint(risk_bp)
    app.register_blueprint(permissions_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(activity_bp)
    app.register_blueprint(plan_bp)
    app.register_blueprint(consultant_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(agent_bp)
    app.register_blueprint(valuation_bp)
    app.register_blueprint(suitability_bp)
    app.register_blueprint(ingestion_bp)
    app.register_blueprint(reconciliation_bp)
    app.register_blueprint(monitoring_bp)
    app.register_blueprint(catalogs_bp)
    app.register_blueprint(audit_log_bp)
    app.register_blueprint(integrations_bp)
    app.register_blueprint(tablero_bp)
