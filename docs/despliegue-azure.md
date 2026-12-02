# Despliegue en Azure — Viajes y zonas

Estado de la infraestructura del servicio en Azure y los pasos que faltan para
el despliegue automático (Issue #12). Plataforma elegida: **Azure Container Apps
(ACA)** para ejecutar los contenedores, **Azure Container Registry (ACR)**
—compartido del clúster— para las imágenes, y **Azure Database for PostgreSQL**
como persistencia. Un servicio por API (CRUD y MID por separado).

## Región

La suscripción (Azure for Students) restringe las regiones por política. Las
permitidas son: `brazilsouth`, `mexicocentral`, `canadacentral`, `francecentral`,
`northcentralus`. Se usa **`northcentralus`**. El clúster debería usar la misma
región en los tres grupos para reducir latencia hacia el gateway.

## Recursos ya creados

| Recurso | Nombre / valor |
|---|---|
| Grupo de recursos | `rg-rodar-viajes` |
| PostgreSQL Flexible Server | `pg-rodar-viajes` (Burstable B1ms, PostgreSQL 16) |
| Host de la BD | `pg-rodar-viajes.postgres.database.azure.com` |
| Base de datos | `viajes_zonas` (extensión PostGIS 3.6 habilitada) |
| Esquema | migración Alembic `0001` aplicada; 4 zonas semilla cargadas |
| Entorno de Container Apps | `env-rodar-viajes` |
| Dominio base del entorno | `mangobeach-f9825020.northcentralus.azurecontainerapps.io` |

Las URLs públicas de los servicios, una vez creadas las Container Apps, tendrán
la forma `viajes-crud.<dominio-base>` y `viajes-mid.<dominio-base>`.

### Providers registrados en la suscripción

`Microsoft.DBforPostgreSQL`, `Microsoft.App`, `Microsoft.OperationalInsights`
(y `Microsoft.ContainerRegistry` para el ACR).

## GitHub Secrets

Cargados en **Settings → Secrets and variables → Actions**:

| Secret | Estado |
|---|---|
| `AZURE_RESOURCE_GROUP` = `rg-rodar-viajes` | cargado |
| `DATABASE_URL` (con sslmode=require) | cargado |
| `ACA_APP_CRUD` = `viajes-crud` | cargado |
| `ACA_APP_MID` = `viajes-mid` | cargado |

Pendientes (dependen del ACR compartido, del Service Principal y del gateway):
`ACR_LOGIN_SERVER`, `ACR_USERNAME`, `ACR_PASSWORD`, `AZURE_CREDENTIALS`,
`GATEWAY_URL`, `GATEWAY_CLIENT_ID`, `CUENTAS_URL`, `FLOTA_URL`.

## Pasos que faltan

1. **ACR compartido** (lo crea el líder del clúster). Obtener login server,
   usuario y contraseña, y cargarlos como secrets `ACR_*`.
2. **Crear las dos Container Apps** apuntando a las imágenes del ACR:
   ```bash
   RG=rg-rodar-viajes; ENV=env-rodar-viajes; ACR=<login-server-del-acr>
   # CRUD (puerto 8100): expone /health
   az containerapp create -n viajes-crud -g $RG --environment $ENV \
     --image $ACR/viajes-crud:latest --target-port 8100 --ingress external \
     --secrets database-url="<DATABASE_URL>" gateway-secret="<GATEWAY_SECRET>" \
     --env-vars DATABASE_URL=secretref:database-url GATEWAY_SECRET=secretref:gateway-secret
   # MID (puerto 8101): expone /health
   az containerapp create -n viajes-mid -g $RG --environment $ENV \
     --image $ACR/viajes-mid:latest --target-port 8101 --ingress external \
     --secrets gateway-client-secret="<...>" \
     --env-vars GATEWAY_URL=https://rodar-api-gateway.azure-api.net \
                GATEWAY_TOKEN_URL=https://rodar-api-gateway.azure-api.net/token \
                GATEWAY_CLIENT_ID=mid-viajes HTTP_TIMEOUT_S=15 \
                CUENTAS_URL=https://rodar-api-gateway.azure-api.net/cuentas \
                FLOTA_URL=https://rodar-api-gateway.azure-api.net/flota \
                GATEWAY_CLIENT_SECRET=secretref:gateway-client-secret
   ```
   (Las variables `NOMINATIM_*` del MID también deben pasarse; ver `.env.example`.)
3. **Service Principal** para que el pipeline despliegue (menor privilegio,
   alcance al grupo de recursos):
   ```bash
   az ad sp create-for-rbac --name "sp-rodar-viajes" --role contributor \
     --scopes /subscriptions/<sub-id>/resourceGroups/rg-rodar-viajes --sdk-auth
   ```
   Pegar el JSON completo como secret `AZURE_CREDENTIALS`.
4. **Coordinar con el gateway**: entregar las URLs de `viajes-crud` y `viajes-mid`
   para que el gateway enrute `/viajes` y `/viajes/zonas`. Recibir `GATEWAY_URL`,
   `GATEWAY_CLIENT_ID`/`SECRET` y las URLs de Cuentas y Flota.

Con el ACR, las Container Apps, el Service Principal y los secrets completos, el
workflow `deploy.yml` publica las imágenes, actualiza ambas Container Apps y
ejecuta el smoke test `/health`.

## Cuidado con el crédito

PostgreSQL y las Container Apps consumen crédito mientras están activas. Usar los
tiers más pequeños y, al terminar la demostración, borrar los recursos:

```bash
az group delete --name rg-rodar-viajes --yes --no-wait
```
