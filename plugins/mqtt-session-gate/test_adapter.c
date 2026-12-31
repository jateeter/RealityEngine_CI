/* Native mock broker, actual OpenSSL certificate parsing; no broker or TLS listener. */
#include <mosquitto.h>
#include <mosquitto/broker_plugin.h>
#include <openssl/pem.h>
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
struct mosquitto {const char *id;X509 *certificate;};
static MOSQ_FUNC_generic_callback callbacks[40];static void*users[40];static int kicked;
static time_t clock_now=1700000000;
time_t sg_test_now(void){return clock_now;}
void *mosquitto_client_certificate(const struct mosquitto*c){return c->certificate?X509_dup(c->certificate):NULL;}
const char *mosquitto_client_id(const struct mosquitto*c){return c->id;}
void mosquitto_log_printf(int level,const char*fmt,...){(void)level;(void)fmt;}
int mosquitto_kick_client_by_clientid(const char*id,bool will){assert(id&&!will);kicked++;return 0;}
int mosquitto_callback_register(mosquitto_plugin_id_t*i,int e,MOSQ_FUNC_generic_callback cb,const void*event_data,void*u){(void)i;(void)event_data;assert(e<40);callbacks[e]=cb;users[e]=u;return 0;}
int mosquitto_callback_unregister(mosquitto_plugin_id_t*i,int e,MOSQ_FUNC_generic_callback cb,const void*event_data){(void)i;(void)cb;(void)event_data;callbacks[e]=NULL;users[e]=NULL;return 0;}
static int auth(struct mosquitto*c,char*username){struct mosquitto_evt_basic_auth e={0};e.client=c;e.username=username;return callbacks[MOSQ_EVT_BASIC_AUTH](MOSQ_EVT_BASIC_AUTH,&e,users[MOSQ_EVT_BASIC_AUTH]);}
static int acl(struct mosquitto*c){struct mosquitto_evt_acl_check e={0};e.client=c;return callbacks[MOSQ_EVT_ACL_CHECK](MOSQ_EVT_ACL_CHECK,&e,users[MOSQ_EVT_ACL_CHECK]);}
int main(int argc,char**argv){
 assert(argc==4);FILE*f=fopen(argv[3],"r");assert(f);X509*cert=PEM_read_X509(f,NULL,NULL,NULL);fclose(f);assert(cert);
 struct mosquitto_opt options[2]={{"policy",argv[1]},{"journal",argv[2]}};void*u=NULL;int version=5;
 assert(mosquitto_plugin_version(1,&version)==5);version=4;assert(mosquitto_plugin_version(1,&version)==-1);
 assert(mosquitto_plugin_init(NULL,&u,options,1)!=0);assert(mosquitto_plugin_init(NULL,&u,options,2)==0);
 struct mosquitto good={"fixture.primary",cert},duplicate={"fixture.primary",cert},missing={"fixture.primary",NULL},foreign={"victim.primary",cert};
 assert(auth(&missing,"fixture-producer")==MOSQ_ERR_AUTH);
 assert(auth(&foreign,"fixture-producer")==MOSQ_ERR_AUTH);
 assert(auth(&good,"other-username")==MOSQ_ERR_AUTH);
 assert(auth(&good,"fixture-producer")==MOSQ_ERR_SUCCESS);
 assert(auth(&duplicate,"fixture-producer")==MOSQ_ERR_AUTH);
 assert(acl(&good)==MOSQ_ERR_PLUGIN_DEFER);assert(acl(&duplicate)==MOSQ_ERR_ACL_DENIED);
 struct mosquitto_evt_disconnect dc={0};dc.client=&duplicate;dc.reason=0;callbacks[MOSQ_EVT_DISCONNECT](10,&dc,users[10]);assert(acl(&good)==MOSQ_ERR_PLUGIN_DEFER);
 clock_now=1700000600;assert(acl(&good)==MOSQ_ERR_ACL_DENIED);callbacks[MOSQ_EVT_TICK](9,NULL,users[9]);assert(kicked==1);
 assert(mosquitto_plugin_cleanup(u,NULL,0)==0);
 clock_now=1700000000;assert(mosquitto_plugin_init(NULL,&u,options,2)==0);assert(auth(&good,"fixture-producer")==MOSQ_ERR_AUTH);assert(mosquitto_plugin_cleanup(u,NULL,0)==0);
 X509_free(cert);puts("ADAPTER_CERTIFICATE_CALLBACK_EXPIRY_AND_RESTART_CHECKS_PASS");return 0;
}
