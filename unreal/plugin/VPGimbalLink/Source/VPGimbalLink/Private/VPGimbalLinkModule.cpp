// VPGimbalLinkModule.cpp
#include "CoreMinimal.h"
#include "Modules/ModuleManager.h"
#include "Containers/Ticker.h"
#include "HAL/Runnable.h"
#include "HAL/RunnableThread.h"
#include "Sockets.h"
#include "SocketSubsystem.h"
#include "Interfaces/IPv4/IPv4Address.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Dom/JsonObject.h"
#include "EngineUtils.h"
#include "CineCameraActor.h"
#include "Editor.h"
#include "Engine/World.h"
#include "Engine/Level.h"

DEFINE_LOG_CATEGORY_STATIC(LogVPGimbalLink, Log, All);

namespace
{
    /** Разделяемые целевые углы (пишет поток UDP, читает тикер). */
    struct FAngles
    {
        std::atomic<float> Pan{0.f};
        std::atomic<float> Tilt{0.f};
        std::atomic<float> Roll{0.f};
        std::atomic<double> Stamp{0.0};
        std::atomic<int32> Packets{0};
    };
    FAngles GAngles;

    class FUdpWorker final : public FRunnable
    {
    public:
        FUdpWorker(int32 InPort) : Port(InPort) {}
        virtual ~FUdpWorker() override { Stop(); }

        virtual bool Init() override
        {
            ISocketSubsystem* Sockets = ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM);
            if (!Sockets)
            {
                return false;
            }
            Socket = Sockets->CreateSocket(NAME_DGram, TEXT("VPGimbalLink"));
            if (!Socket)
            {
                return false;
            }
            Socket->SetNonBlocking(false);
            Socket->SetRecvErr(false);
            TSharedRef<FInternetAddr> Addr = Sockets->CreateInternetAddr();
            Addr->SetIp(0x7F000001); // 127.0.0.1
            Addr->SetPort(Port);
            if (!Socket->Bind(*Addr))
            {
                UE_LOG(LogVPGimbalLink, Error, TEXT("UDP bind failed on %d"), Port);
                return false;
            }
            UE_LOG(LogVPGimbalLink, Log, TEXT("UDP слушает 127.0.0.1:%d"), Port);
            return true;
        }

        virtual uint32 Run() override
        {
            TArray<uint8> Buffer;
            Buffer.SetNumUninitialized(2048);
            while (!bStop)
            {
                int32 Read = 0;
                if (Socket && Socket->Recv(Buffer.GetData(), Buffer.Num(), Read, ESocketReceiveFlags::None) && Read > 0)
                {
                    FString Text = FString(Read, UTF8_TO_TCHAR(reinterpret_cast<const ANSICHAR*>(Buffer.GetData())));
                    TSharedPtr<FJsonObject> Root;
                    TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Text);
                    if (FJsonSerializer::Deserialize(Reader, Root) && Root.IsValid())
                    {
                        GAngles.Pan.store(static_cast<float>(Root->GetNumberField(TEXT("pan"))));
                        GAngles.Tilt.store(static_cast<float>(Root->GetNumberField(TEXT("tilt"))));
                        GAngles.Roll.store(static_cast<float>(Root->GetNumberField(TEXT("roll"))));
                        GAngles.Stamp.store(FPlatformTime::Seconds());
                        GAngles.Packets.fetch_add(1);
                    }
                }
            }
            return 0;
        }

        virtual void Stop() override
        {
            bStop = true;
            if (Thread)
            {
                Thread->WaitForCompletion();
                delete Thread;
                Thread = nullptr;
            }
            if (Socket)
            {
                Socket->Close();
                ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);
                Socket = nullptr;
            }
        }

        void StartThread()
        {
            Thread = FRunnableThread::Create(this, TEXT("VPGimbalLinkUDP"), 0, TPri_Normal);
        }

    private:
        int32 Port;
        FSocket* Socket = nullptr;
        FRunnableThread* Thread = nullptr;
        std::atomic<bool> bStop{false};
    };

    TUniquePtr<FUdpWorker> GWorker;
    FTSTicker::FDelegateHandle GTickHandle;
    int32 GApplied = 0;

    bool TickApply(float DeltaTime)
    {
        const double Age = FPlatformTime::Seconds() - GAngles.Stamp.load();
        if (Age > 1.5 || !GEditor)
        {
            return true;
        }
        UWorld* World = GEditor->GetEditorWorldContext().World();
        if (!World)
        {
            return true;
        }
        const float Pan = GAngles.Pan.load();
        const float Tilt = GAngles.Tilt.load();
        const float Roll = GAngles.Roll.load();
        const FRotator Rot(Tilt, -Pan, -Roll);
        for (TActorIterator<ACineCameraActor> It(World); It; ++It)
        {
            ACineCameraActor* Cam = *It;
            if (Cam && Cam->GetActorLabel() == TEXT("VP_Camera"))
            {
                Cam->SetActorRotation(Rot);
                ++GApplied;
                if (GApplied % 120 == 0)
                {
                    UE_LOG(LogVPGimbalLink, Verbose, TEXT("applied yaw=%.2f pitch=%.2f packets=%d age=%.2fs"),
                        Rot.Yaw, Rot.Pitch, GAngles.Packets.load(), Age);
                }
                break;
            }
        }
        return true;
    }
}

class FVPGimbalLinkModule final : public IModuleInterface
{
public:
    virtual void StartupModule() override
    {
        GWorker = MakeUnique<FUdpWorker>(55600);
        if (GWorker->Init())
        {
            GWorker->StartThread();
            GTickHandle = FTSTicker::GetCoreTicker().AddTicker(
                FTickerDelegate::CreateStatic(&TickApply), 0.0f);
            UE_LOG(LogVPGimbalLink, Log, TEXT("VPGimbalLink C++ module started"));
        }
        else
        {
            UE_LOG(LogVPGimbalLink, Warning, TEXT("VPGimbalLink: UDP init failed"));
        }
    }

    virtual void ShutdownModule() override
    {
        if (GTickHandle.IsValid())
        {
            FTSTicker::GetCoreTicker().RemoveTicker(GTickHandle);
        }
        GWorker.Reset();
        UE_LOG(LogVPGimbalLink, Log, TEXT("VPGimbalLink C++ module stopped"));
    }
};

IMPLEMENT_MODULE(FVPGimbalLinkModule, VPGimbalLink)
