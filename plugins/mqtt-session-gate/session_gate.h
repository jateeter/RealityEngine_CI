#ifndef EI_SESSION_GATE_H
#define EI_SESSION_GATE_H
#include <stdint.h>
#define SG_MAX 32
#define SG_NAME 128
/* Runtime-owned private policy/journal, not an autonomous issuer or grant service. */
typedef struct session_gate session_gate;
session_gate *sg_open(const char *policy, const char *journal);
int sg_admit(session_gate *,const char *cn,const char *leaf,const char *id,uintptr_t token);
int sg_release(session_gate *,uintptr_t token,int clean);
int sg_active(session_gate *,uintptr_t token);
int sg_expire(session_gate *,char id[SG_NAME]);
void sg_close(session_gate *);
int sg_identifier(const char *);
#endif
