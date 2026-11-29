#include "kid_app/pet_atomic_ledger.h"

#include <cinttypes>
#include <cstdio>
#include <cstring>
#include <limits>

namespace kid_app {
namespace {
using Ledger = PetAtomicLedger;
using Blob = Ledger::Store::Blob;
constexpr size_t kPetOffset = 28;
constexpr size_t kQueueOffset = kPetOffset + PetCheckpointCodec::kBytes;
constexpr size_t kEntryBytes = 24;
constexpr size_t kMemoryOffset = kQueueOffset +
                                 kEntryBytes * PetDeviceBridge::kCapacity;
static_assert(kMemoryOffset + 4 == Ledger::kV1Bytes, "v1 layout is frozen");
static_assert(kMemoryOffset + MemoryStore::kBytes + 4 == Ledger::kV2Bytes,
              "v2 appends memory before the CRC");
constexpr size_t kParentOffset = kMemoryOffset + MemoryStore::kBytes;
static_assert(kParentOffset + ParentSettingsCodec::kBytes + 4 == Ledger::kV3Bytes,
              "v3 appends the parent settings before the CRC");
constexpr size_t kCareOffset = kParentOffset + ParentSettingsCodec::kBytes;
static_assert(kCareOffset + CareStore::kBytes + 4 == Ledger::kV4Bytes,
              "v4 appends the care store before the CRC");
constexpr size_t kCareV5Offset = kCareOffset + CareStore::kBytes;
static_assert(kCareV5Offset + CareStore::kV5ExtBytes + 4 == Ledger::kBytes,
              "v5 appends the 32 byte care v5 extension before the CRC");
constexpr uint64_t kMaxSeq = static_cast<uint64_t>(INT64_MAX);

void Put16(Blob& b, size_t p, uint16_t n) {
    b[p] = static_cast<uint8_t>(n);
    b[p+1] = static_cast<uint8_t>(n >> 8);
}
void Put32(Blob& b, size_t p, uint32_t n) {
    for (size_t i=0;i<4;++i) b[p+i] = static_cast<uint8_t>(n >> (8*i));
}
void Put64(Blob& b, size_t p, uint64_t n) {
    for (size_t i=0;i<8;++i) b[p+i] = static_cast<uint8_t>(n >> (8*i));
}
uint16_t Get16(const Blob& b, size_t p) {
    return uint16_t(b[p]) | (uint16_t(b[p+1]) << 8);
}
uint32_t Get32(const Blob& b, size_t p) {
    uint32_t n=0;
    for (size_t i=0;i<4;++i) n |= uint32_t(b[p+i]) << (8*i);
    return n;
}
uint64_t Get64(const Blob& b, size_t p) {
    uint64_t n=0;
    for (size_t i=0;i<8;++i) n |= uint64_t(b[p+i]) << (8*i);
    return n;
}
// CRC over bytes [0, length-4) of a v1..v4 (prefix) or v5 blob.
uint32_t Crc32(const Blob& b, size_t length) {
    uint32_t crc=0xFFFFFFFFu;
    for (size_t i=0;i<length-4;++i) {
        crc ^= b[i];
        for (unsigned j=0;j<8;++j)
            crc = (crc>>1) ^ ((crc&1u) ? 0xEDB88320u : 0);
    }
    return ~crc;
}
size_t LengthOf(uint16_t version) {
    return version==5 ? Ledger::kBytes : version==4 ? Ledger::kV4Bytes :
           version==3 ? Ledger::kV3Bytes : version==2 ? Ledger::kV2Bytes :
           version==1 ? Ledger::kV1Bytes : 0;
}
// Same replay window bookkeeping as PetController::Remember.
bool WasSeen(const PetCheckpoint& c, uint64_t id) {
    for (size_t i=0;i<c.seen_count;++i) if (c.seen[i]==id) return true;
    return false;
}
void Remember(PetCheckpoint* c, uint64_t id) {
    c->seen[c->next_slot]=id;
    c->next_slot=static_cast<uint16_t>((c->next_slot+1)%PetCheckpoint::kSeenCapacity);
    if (c->seen_count<PetCheckpoint::kSeenCapacity) ++c->seen_count;
}
}  // namespace

bool PetAtomicLedger::IsProjectable(PetAction action) {
    switch (action) {
        case PetAction::Feed:
        case PetAction::Pickup:
        case PetAction::VoiceBegin:
        case PetAction::VoiceEnd:
        case PetAction::QuietBegin:
        case PetAction::QuietEnd:
            return true;
        default:
            // Story actions have no book_id in PetEvent, so cannot safely
            // reproduce an approved page on the Python server.
            return false;
    }
}

bool PetAtomicLedger::ValidId(const char* id) {
    if (!id) return false;
    const size_t n = std::strlen(id);
    if (n<3 || n>63) return false;
    for (size_t i=0;i<n;++i) {
        const char c=id[i];
        if (!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||
              (c>='0'&&c<='9')||(i && (c=='_'||c=='-'))))
            return false;
    }
    return true;
}

bool PetAtomicLedger::Encode(const PetCheckpoint& pet,
                             const PetDeviceBridge::State& q,
                             const MemoryStore& memory,
                             const ParentSettings& parent,
                             const CareStore& care, uint16_t version,
                             uint64_t generation, Blob* output) {
    const size_t length=LengthOf(version);
    if (!output || !length || generation==0 || q.count>PetDeviceBridge::kCapacity ||
        q.next_sequence==0 || q.next_sequence>kMaxSeq ||
        q.next_sequence<=q.count) return false;
    // v1 has no memory section; only an empty memory can round-trip it.
    if (version==1 && !(memory==MemoryStore{})) return false;
    // v1/v2 have no parent section; only the defaults can round-trip them.
    if (version<3 && parent!=ParentSettings{}) return false;
    // v1..v3 have no care section; only an empty care store round-trips them.
    if (version<4 && care!=CareStore{}) return false;
    // v4 has no v5 care extension and only v4 stickers (bits 0..18).
    if (version<5 && (care.HasV5Data() || (care.Stickers() & ~kV4AllStickers))) return false;

    PetCheckpointCodec::Blob pet_blob{};
    if (!PetCheckpointCodec::Encode(pet,generation,&pet_blob)) return false;

    Blob b{};
    b[0]='K'; b[1]='P'; b[2]='A'; b[3]='J';
    Put16(b,4,version);
    Put16(b,6,static_cast<uint16_t>(length));
    Put64(b,8,generation);
    Put64(b,16,q.next_sequence);
    Put16(b,24,q.count);
    for (size_t i=0;i<pet_blob.size();++i) b[kPetOffset+i]=pet_blob[i];

    for (size_t i=0;i<q.count;++i) {
        const auto& r=q.pending[i];
        if (!r.event_id || !IsProjectable(r.action) ||
            r.sequence != q.next_sequence-q.count+i) return false;
        for (size_t j=0;j<i;++j)
            if (q.pending[j].event_id==r.event_id) return false;
        const size_t p=kQueueOffset+kEntryBytes*i;
        Put64(b,p,r.event_id);
        Put64(b,p+8,r.sequence);
        b[p+16]=static_cast<uint8_t>(r.action);
    }
    if (version>=2 &&
        !memory.Encode(b.data()+kMemoryOffset,MemoryStore::kBytes)) return false;
    if (version>=3 &&
        !ParentSettingsCodec::Encode(parent,b.data()+kParentOffset,
                                     ParentSettingsCodec::kBytes)) return false;
    if (version>=4 &&
        !care.Encode(b.data()+kCareOffset,CareStore::kBytes)) return false;
    if (version==5 &&
        !care.EncodeV5Ext(b.data()+kCareV5Offset,CareStore::kV5ExtBytes)) return false;
    Put32(b,length-4,Crc32(b,length));
    *output=b;
    return true;
}

bool PetAtomicLedger::Decode(const Blob& b, size_t length, PetCheckpoint* pet,
                             PetDeviceBridge::State* queue, MemoryStore* memory,
                             ParentSettings* parent, CareStore* care,
                             uint64_t* generation) {
    const uint16_t version=length==kBytes ? 5 : length==kV4Bytes ? 4 :
                           length==kV3Bytes ? 3 : length==kV2Bytes ? 2 :
                           length==kV1Bytes ? 1 : 0;
    if (!pet || !queue || !memory || !parent || !care || !generation || !version ||
        b[0]!='K'||b[1]!='P'||b[2]!='A'||b[3]!='J' ||
        Get16(b,4)!=version || Get16(b,6)!=length ||
        b[26] || b[27] ||
        Get32(b,length-4)!=Crc32(b,length)) return false;

    const uint64_t gen=Get64(b,8);
    PetCheckpointCodec::Blob pet_blob{};
    for (size_t i=0;i<pet_blob.size();++i) pet_blob[i]=b[kPetOffset+i];
    PetCheckpoint candidate{};
    uint64_t nested_gen=0;
    if (!PetCheckpointCodec::Decode(pet_blob,&candidate,&nested_gen) ||
        gen==0 || gen!=nested_gen) return false;

    PetDeviceBridge::State q{};
    q.next_sequence=Get64(b,16);
    q.count=Get16(b,24);
    if (q.count>PetDeviceBridge::kCapacity) return false;
    for (size_t i=0;i<PetDeviceBridge::kCapacity;++i) {
        const size_t p=kQueueOffset+kEntryBytes*i;
        if (i<q.count) {
            q.pending[i].event_id=Get64(b,p);
            q.pending[i].sequence=Get64(b,p+8);
            q.pending[i].action=static_cast<PetAction>(b[p+16]);
            for (size_t j=17;j<kEntryBytes;++j) if (b[p+j]) return false;
        } else {
            for (size_t j=0;j<kEntryBytes;++j) if (b[p+j]) return false;
        }
    }
    // v1 -> v2 migration: a v1 blob carries no memory, so it starts empty.
    MemoryStore mem{};
    if (version>=2 &&
        !MemoryStore::Decode(b.data()+kMemoryOffset,MemoryStore::kBytes,&mem))
        return false;
    // v2 -> v3 migration: the parent menu has not run yet, so defaults.
    ParentSettings settings{};
    if (version>=3 &&
        !ParentSettingsCodec::Decode(b.data()+kParentOffset,
                                     ParentSettingsCodec::kBytes,&settings))
        return false;
    // v3 -> v4 migration: nothing cared for yet, so an empty care store.
    CareStore cs{};
    if (version>=4 &&
        !CareStore::Decode(b.data()+kCareOffset,CareStore::kBytes,&cs))
        return false;
    // v4 blobs may only hold v4 stickers (bits 0..18).
    if (version==4 && (cs.Stickers() & ~kV4AllStickers)) return false;
    // v4 -> v5 migration: v4 blobs keep default v5 extension fields; v5 decodes them.
    if (version==5 &&
        !cs.DecodeV5Ext(b.data()+kCareV5Offset,CareStore::kV5ExtBytes))
        return false;
    Blob check{};
    if (!Encode(candidate,q,mem,settings,cs,version,gen,&check)) return false;
    for (size_t i=0;i<length;++i) if (check[i]!=b[i]) return false;
    *pet=candidate;
    *queue=q;
    *memory=mem;
    *parent=settings;
    *care=cs;
    *generation=gen;
    return true;
}

PetAtomicLedger::LoadResult PetAtomicLedger::Load() {
    if (initialized_ || storage_empty_) return LoadResult::StorageError;
    bool corrupt=false, failed=false;
    uint64_t best_gen=0;
    int best_slot=-1;
    PetCheckpoint best_pet{};
    PetDeviceBridge::State best_queue{};
    MemoryStore best_memory{};
    ParentSettings best_parent{};
    CareStore best_care{};

    for (unsigned slot=0;slot<2;++slot) {
        Blob b{};
        size_t length=0;
        auto result=store_.Read(slot,&b,&length);
        if (result==BlobReadStatus::Error) {failed=true;continue;}
        if (result==BlobReadStatus::NotFound) continue;
        PetCheckpoint p{};
        PetDeviceBridge::State q{};
        MemoryStore m{};
        ParentSettings s{};
        CareStore c{};
        uint64_t gen=0;
        if (!Decode(b,length,&p,&q,&m,&s,&c,&gen)) {corrupt=true;continue;}
        if (gen>best_gen) {
            best_gen=gen;
            best_pet=p;
            best_queue=q;
            best_memory=m;
            best_parent=s;
            best_care=c;
            best_slot=static_cast<int>(slot);
        }
    }
    if (failed) return LoadResult::StorageError;
    if (best_slot<0) {
        if (corrupt) return LoadResult::Corrupt;
        storage_empty_=true;
        return LoadResult::Empty;
    }

    // Never restore an interrupted microphone/speech transaction as active.
    if (best_pet.snapshot.mode==PetMode::Listening ||
        best_pet.snapshot.mode==PetMode::Speaking) {
        best_pet.snapshot.mode=PetMode::Idle;
        best_pet.snapshot.mood=PetMood::Neutral;
    }
    if (!controller_.RestoreCheckpoint(best_pet)) return LoadResult::Corrupt;
    queue_=best_queue;
    memory_=best_memory;
    parent_=best_parent;
    care_=best_care;
    generation_=best_gen;
    active_slot_=best_slot;
    initialized_=true;
    return LoadResult::Ready;
}

bool PetAtomicLedger::Commit(const PetCheckpoint& pet,
                             const PetDeviceBridge::State& queue,
                             const MemoryStore& memory,
                             const ParentSettings* next_parent,
                             const CareStore* next_care) {
    if (generation_==std::numeric_limits<uint64_t>::max()) return false;
    const ParentSettings& parent=next_parent ? *next_parent : parent_;
    const CareStore& care=next_care ? *next_care : care_;
    Blob next{};
    if (!Encode(pet,queue,memory,parent,care,5,generation_+1,&next)) return false;
    const unsigned slot=active_slot_==0 ? 1u : 0u;
    if (!store_.Write(slot,next)) return false;
    // Save order: commit single storage blob before acknowledging in memory.
    if (!controller_.RestoreCheckpoint(pet)) return false;  // verified by Encode
    queue_=queue;
    memory_=memory;
    parent_=parent;
    care_=care;
    ++generation_;
    active_slot_=static_cast<int>(slot);
    initialized_=true;
    return true;
}

bool PetAtomicLedger::InitializeFresh() {
    if (!storage_empty_ || initialized_) return false;
    return Commit(controller_.ExportCheckpoint(),PetDeviceBridge::State{},
                  MemoryStore{});
}

bool PetAtomicLedger::ImportLegacyForFreshServer(
        const PetCheckpoint& checkpoint, uint64_t legacy_generation) {
    if (!storage_empty_ || initialized_ || legacy_generation==0 ||
        legacy_generation==std::numeric_limits<uint64_t>::max())
        return false;
    // Preflight must verify remote cursor==0 and old bridge has no events.
    const uint64_t previous=generation_;
    generation_=legacy_generation;
    if (!Commit(checkpoint,PetDeviceBridge::State{},MemoryStore{})) {
        generation_=previous;
        return false;
    }
    return true;
}

bool PetAtomicLedger::ImportLegacyLocal(const PetCheckpoint& checkpoint,
                                        uint64_t legacy_generation,
                                        const ParentSettings& parent) {
    if (!storage_empty_ || initialized_ ||
        legacy_generation==std::numeric_limits<uint64_t>::max() ||
        !ValidParentSettings(parent))
        return false;
    const uint64_t previous=generation_;
    generation_=legacy_generation;
    if (!Commit(checkpoint,PetDeviceBridge::State{},MemoryStore{},&parent)) {
        generation_=previous;
        return false;
    }
    return true;
}

CommitResult PetAtomicLedger::ApplyDurably(const PetEvent& event,
                                           PetEffects* effects,
                                           uint32_t day) {
    if (!effects) return CommitResult::Rejected;
    *effects=PetEffects{};
    if (!initialized_) return CommitResult::StorageError;
    const PetCheckpoint before=controller_.ExportCheckpoint();
    PetEffects proposed_effects{};
    const auto outcome=controller_.Apply(event,&proposed_effects);
    if (outcome==PetResult::Duplicate) return CommitResult::Duplicate;
    if (outcome==PetResult::Rejected) return CommitResult::Rejected;

    PetDeviceBridge::State pending=queue_;
    bool can_commit=true;
    if (project_ && IsProjectable(event.action)) {
        if (pending.count==PetDeviceBridge::kCapacity ||
            pending.next_sequence>=kMaxSeq) {
            can_commit=false;
        } else {
            pending.pending[pending.count++] = {
                event.id,pending.next_sequence,event.action
            };
            ++pending.next_sequence;
        }
    }

    // Today's feed / greeting counters ride in the same commit, so a
    // replayed (Duplicate) event can never count twice.
    MemoryStore memory=memory_;
    memory.NotePetAction(event.action,day);
    // A new active day may finish a growth milestone: its sticker too.
    CareStore care=care_;
    if (event.action==PetAction::Feed && day) care.NoteWeekActivity(day,kWeekEat);
    care.EarnStickers(memory.GetGrowth());

    // One physical NVS commit contains both updated controller checkpoint
    // and outbound message. A write failure restores the entire live state.
    if (!can_commit || !Commit(controller_.ExportCheckpoint(),pending,memory,
                               nullptr,&care)) {
        if (!controller_.RestoreCheckpoint(before)) return CommitResult::StorageError;
        return CommitResult::StorageError;
    }
    *effects=proposed_effects;
    return CommitResult::Committed;
}

CommitResult PetAtomicLedger::RecordMemory(const MemoryEvent& event,
                                           uint32_t care_minute) {
    if (!initialized_) return CommitResult::StorageError;
    if (!event.id) return CommitResult::Rejected;
    PetCheckpoint pet=controller_.ExportCheckpoint();
    if (WasSeen(pet,event.id)) return CommitResult::Duplicate;
    MemoryStore memory=memory_;
    if (memory.Apply(event)!=MemoryResult::Applied) return CommitResult::Rejected;
    CareStore care=care_;
    if (event.kind==MemoryEventKind::MemoryCleared) {
        care.WipeChildData();  // V8: forgetting the child forgets the care too
    } else {
        if (event.kind==MemoryEventKind::GameCompleted) {
            care.NoteGameCompleted(event.option,care_minute,event.day);
        } else if (event.kind==MemoryEventKind::BookFinished) {
            care.NotePlay(care_minute);
            if (event.day) care.NoteWeekActivity(event.day,kWeekPlay);
        }
        care.EarnStickers(memory.GetGrowth());
    }
    Remember(&pet,event.id);
    // Memory events are not projected to the outbox yet (server sync is V5-05).
    if (!Commit(pet,queue_,memory,nullptr,&care)) return CommitResult::StorageError;
    return CommitResult::Committed;
}

CommitResult PetAtomicLedger::RecordCare(const CareEvent& event,
                                         uint32_t* new_stickers) {
    if (new_stickers) *new_stickers=0;
    if (!initialized_) return CommitResult::StorageError;
    if (!event.id) return CommitResult::Rejected;
    PetCheckpoint pet=controller_.ExportCheckpoint();
    if (WasSeen(pet,event.id)) return CommitResult::Duplicate;
    CareStore care=care_;
    const uint32_t before=care.Stickers();
    if (care.Apply(event)!=CareResult::Applied) return CommitResult::Rejected;
    care.EarnStickers(memory_.GetGrowth());
    Remember(&pet,event.id);
    // Care is local only: no outbox record (the snapshot reports stickers).
    if (!Commit(pet,queue_,memory_,nullptr,&care)) return CommitResult::StorageError;
    if (new_stickers) *new_stickers=care.Stickers() & ~before;
    return CommitResult::Committed;
}

bool PetAtomicLedger::Seen(uint64_t id) const {
    return initialized_ && id && WasSeen(controller_.ExportCheckpoint(),id);
}

CommitResult PetAtomicLedger::SetParentSettings(uint64_t id,
                                                const ParentSettings& settings) {
    if (!initialized_) return CommitResult::StorageError;
    if (!id) return CommitResult::Rejected;
    PetCheckpoint pet=controller_.ExportCheckpoint();
    if (WasSeen(pet,id)) return CommitResult::Duplicate;
    if (!ValidParentSettings(settings)) return CommitResult::Rejected;
    Remember(&pet,id);
    // Only the replay window changes in the pet checkpoint: no interaction,
    // mood or outbox record (not projected to the server yet).
    if (!Commit(pet,queue_,memory_,&settings)) return CommitResult::StorageError;
    return CommitResult::Committed;
}

bool PetAtomicLedger::Peek(PetDeviceBridge::Record* out) const {
    if (!initialized_ || !out || !queue_.count) return false;
    *out=queue_.pending[0];
    return true;
}

PetAtomicLedger::AckResult PetAtomicLedger::Acknowledge(
        const PetDeviceBridge::ServerAck& ack, const char* device_id) {
    if (!initialized_ || !queue_.count) return AckResult::Empty;
    if (!ValidId(device_id) || !ack.message_id) return AckResult::Mismatch;
    const auto& first=queue_.pending[0];
    char expected[96]{};
    const int n=std::snprintf(expected,sizeof(expected),"%s:%016" PRIx64,
                              device_id,first.event_id);
    if (n<1 || static_cast<size_t>(n)>=sizeof(expected) ||
        ack.sequence!=first.sequence ||
        std::strcmp(expected,ack.message_id)!=0) return AckResult::Mismatch;
    if (!ack.accepted || ack.server_version==0) return AckResult::Rejected;
    PetDeviceBridge::State next=queue_;
    for (size_t i=1;i<next.count;++i) next.pending[i-1]=next.pending[i];
    next.pending[--next.count]={};
    if (!Commit(controller_.ExportCheckpoint(),next,memory_))
        return AckResult::StorageError;
    return AckResult::Confirmed;
}

}  // namespace kid_app
