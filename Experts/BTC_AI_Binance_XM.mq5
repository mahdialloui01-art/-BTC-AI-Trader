//+------------------------------------------------------------------+
//| BTC AI Trader - Binance analysis / XM MT5 demo execution         |
//| Binance is analysis-only. All orders are placed by this EA on XM. |
//+------------------------------------------------------------------+
#property strict
#property version   "1.02"
#property description "Demo-only BTCUSD execution using Binance BTCUSDT closed candles."

#include <Trade/Trade.mqh>
CTrade trade;

input bool   EnableDemoTrading = false; // Keep false until compiled and checked on XM Demo.
input string ExpectedServer = "XMGlobal-MT5 2";
input string BridgeBaseUrl = "https://btc-ai-trader-ad42.onrender.com";
input string BridgeSharedSecret = ""; // Set the same secret as Render BRIDGE_SHARED_SECRET
input string BinanceSymbol = "BTCUSDT";
input ulong  MagicNumber = 8122026;
input double RiskPercentPerTrade = 0.25; // Scales with account balance
input double MaxRiskPerTradeUSD = 0.30; // Hard dollar cap per trade
input double TargetProfitUSD = 2.00;
input double EstimatedRoundTripCommissionPerLot = 1.00;
input double MaxBinanceXmBasisPercent = 0.35;
input int    MaxSpreadPoints = 1500;
input int    SlippagePoints = 100;
input int    AtrPeriod = 14;
input double AtrStopMultiplier = 1.5;
input int    RequestTimeoutMs = 1500;
input int    PollIntervalSeconds = 1;
input int    CandleRefreshSeconds = 5;
input int    SpotStaleSeconds = 5;

datetime lastProcessedM1Open = 0;
datetime lastCandleRefresh = 0;
datetime lastSpotPoll = 0;
datetime lastSpotUpdate = 0;
datetime lastBridgePoll = 0;
datetime lastBridgeStatus = 0;
double binanceSpotPrice = 0.0;
int cachedDirection = 0;
double cachedAtr = 0.0;
double m1Closes[], m1Highs[], m1Lows[], m5Closes[], m5Highs[], m5Lows[];
bool tradingArmed = false;
string lastStatus = "STARTING";
string startButton = "BTC_AI_START";
string stopButton = "BTC_AI_STOP";

void CreateControlButton(const string name, const string caption, int x, color bg)
{
   if(ObjectFind(0, name) >= 0) ObjectDelete(0, name);
   ObjectCreate(0, name, OBJ_BUTTON, 0, 0, 0);
   ObjectSetInteger(0, name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, name, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(0, name, OBJPROP_YDISTANCE, 20);
   ObjectSetInteger(0, name, OBJPROP_XSIZE, 95);
   ObjectSetInteger(0, name, OBJPROP_YSIZE, 28);
   ObjectSetInteger(0, name, OBJPROP_BGCOLOR, bg);
   ObjectSetInteger(0, name, OBJPROP_COLOR, clrWhite);
   ObjectSetInteger(0, name, OBJPROP_BORDER_COLOR, clrDimGray);
   ObjectSetString(0, name, OBJPROP_TEXT, caption);
}

void UpdateStatusPanel()
{
   Comment("BTC AI Trader | ", lastStatus,
           "\nServer: ", AccountInfoString(ACCOUNT_SERVER),
           " | DEMO: ", (IsExpectedDemo() ? "YES" : "NO"),
           "\nEntry control: ", (tradingArmed ? "STARTED" : "STOPPED"),
           "\nBinance BTCUSDT: ", (binanceSpotPrice > 0 ? DoubleToString(binanceSpotPrice, 2) : "NO DATA"),
           " | age: ", (lastSpotUpdate > 0 ? IntegerToString((int)(TimeLocal()-lastSpotUpdate)) + "s" : "N/A"),
           "\nSignal: ", (cachedDirection > 0 ? "BUY" : (cachedDirection < 0 ? "SELL" : "WAIT")),
           "\nSTOP prevents new entries; broker SL/TP remain on open positions.");
}

bool IsExpectedDemo()
{
   string server = AccountInfoString(ACCOUNT_SERVER);
   long mode = AccountInfoInteger(ACCOUNT_TRADE_MODE);
   if(StringCompare(server, ExpectedServer, false) != 0)
      return false;
   if(mode != ACCOUNT_TRADE_MODE_DEMO)
      return false;
   return true;
}

double ParseBinanceNumber(string token)
{
   StringReplace(token, "\"", "");
   StringTrimLeft(token);
   StringTrimRight(token);
   return StringToDouble(token);
}

bool FetchBinanceCandles(const string interval, double &closes[], double &highs[],
                         double &lows[], datetime &lastOpen)
{
   string url = "https://api.binance.com/api/v3/klines?symbol=" +
                BinanceSymbol + "&interval=" + interval + "&limit=100";
   char data[], result[];
   string headers = "";
   string resultHeaders = "";
   int code = 0;
   ResetLastError();
   int bytes = WebRequest("GET", url, headers, RequestTimeoutMs,
                          data, result, resultHeaders);
   if(bytes != 200)
   {
      lastStatus = "BINANCE_HTTP_ERROR_" + IntegerToString(bytes) +
                   "_ERR_" + IntegerToString(GetLastError());
      return false;
   }
   string json = CharArrayToString(result, 0, -1, CP_UTF8);
   if(StringLen(json) < 100 || StringFind(json, "code") >= 0)
   {
      lastStatus = "BINANCE_BAD_RESPONSE";
      return false;
   }

   ArrayResize(closes, 0);
   ArrayResize(highs, 0);
   ArrayResize(lows, 0);
   int cursor = StringFind(json, "[") + 1;
   int count = 0;
   while(true)
   {
      int rowStart = StringFind(json, "[", cursor);
      if(rowStart < 0) break;
      int rowEnd = StringFind(json, "]", rowStart);
      if(rowEnd < 0) break;
      string row = StringSubstr(json, rowStart + 1, rowEnd - rowStart - 1);
      string fields[];
      int n = StringSplit(row, ',', fields);
      if(n >= 7)
      {
         // Binance kline: open time, open, high, low, close, volume, close time...
         double h = ParseBinanceNumber(fields[2]);
         double l = ParseBinanceNumber(fields[3]);
         double c = ParseBinanceNumber(fields[4]);
         datetime t = (datetime)(StringToInteger(fields[0]) / 1000);
         if(c > 0 && h >= l && l > 0)
         {
            // Ignore the currently forming candle.
            if(t + (interval == "1m" ? 60 : 300) <= TimeGMT())
            {
               ArrayResize(closes, count + 1);
               ArrayResize(highs, count + 1);
               ArrayResize(lows, count + 1);
               closes[count] = c;
               highs[count] = h;
               lows[count] = l;
               lastOpen = t;
               count++;
            }
         }
      }
      cursor = rowEnd + 1;
      if(cursor >= StringLen(json)) break;
   }
   if(count < 60)
   {
      lastStatus = "BINANCE_NOT_ENOUGH_CLOSED_CANDLES";
      return false;
   }
   int staleLimitSeconds = (interval == "1m" ? 180 : 420);
   if(lastOpen <= 0 || (TimeGMT() - lastOpen) > staleLimitSeconds)
   {
      lastStatus = "BLOCKED_STALE_BINANCE_" + interval;
      return false;
   }
   return true;
}


bool FetchBinanceSpot(double &price)
{
   string url = "https://api.binance.com/api/v3/ticker/price?symbol=" + BinanceSymbol;
   char data[], result[];
   string headers = "", resultHeaders = "";
   ResetLastError();
   int code = WebRequest("GET", url, headers, RequestTimeoutMs,
                         data, result, resultHeaders);
   if(code != 200)
   {
      lastStatus = "BINANCE_SPOT_HTTP_" + IntegerToString(code) +
                   "_ERR_" + IntegerToString(GetLastError());
      return false;
   }
   string json = CharArrayToString(result, 0, -1, CP_UTF8);
   int key = StringFind(json, "\"price\":\"");
   if(key < 0)
   {
      lastStatus = "BINANCE_SPOT_BAD_RESPONSE";
      return false;
   }
   int begin = key + 9;
   int finish = StringFind(json, "\"", begin);
   if(finish <= begin) return false;
   string token = StringSubstr(json, begin, finish-begin);
   price = StringToDouble(token);
   if(price <= 0)
   {
      lastStatus = "BINANCE_SPOT_INVALID_PRICE";
      return false;
   }
   return true;
}

double CalcEMA(const double &values[], int period)
{
   int n = ArraySize(values);
   if(n < period) return 0;
   double alpha = 2.0 / (period + 1.0);
   double ema = values[0];
   for(int i = 1; i < n; i++)
      ema = alpha * values[i] + (1.0 - alpha) * ema;
   return ema;
}

double CalcRSI(const double &values[], int period=14)
{
   int n = ArraySize(values);
   if(n <= period) return 50;
   double gains = 0, losses = 0;
   for(int i = n - period; i < n; i++)
   {
      double change = values[i] - values[i-1];
      if(change > 0) gains += change;
      else losses -= change;
   }
   double avgGain = gains / period;
   double avgLoss = losses / period;
   if(avgLoss <= 0) return 100;
   double rs = avgGain / avgLoss;
   return 100.0 - (100.0 / (1.0 + rs));
}

double CalcATR(const double &highs[], const double &lows[],
               const double &closes[], int period)
{
   int n = ArraySize(closes);
   if(n <= period) return 0;
   double total = 0;
   for(int i = n - period; i < n; i++)
   {
      double previous = closes[i-1];
      double tr = MathMax(highs[i]-lows[i],
                 MathMax(MathAbs(highs[i]-previous), MathAbs(lows[i]-previous)));
      total += tr;
   }
   return total / period;
}

int Direction(const double &closes[])
{
   double fast = CalcEMA(closes, 20);
   double slow = CalcEMA(closes, 50);
   double rsi = CalcRSI(closes, 14);
   double last = closes[ArraySize(closes)-1];
   if(fast > slow && rsi >= 53 && last > fast) return 1;
   if(fast < slow && rsi <= 47 && last < fast) return -1;
   return 0;
}

int PositionCap(double balance)
{
   if(balance < 50.0) return 3;
   if(balance < 100.0) return 4;
   if(balance < 150.0) return 5;
   if(balance < 200.0) return 6;
   if(balance < 300.0) return 7;
   if(balance < 500.0) return 8;
   return 10;
}

int CountOurPositions()
{
   int count = 0;
   for(int i = PositionsTotal()-1; i >= 0; i--)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket > 0 && PositionGetString(POSITION_SYMBOL) == _Symbol &&
         (ulong)PositionGetInteger(POSITION_MAGIC) == MagicNumber)
         count++;
   }
   return count;
}

void ManagePositions(int currentDirection)
{
   for(int i = PositionsTotal()-1; i >= 0; i--)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol ||
         (ulong)PositionGetInteger(POSITION_MAGIC) != MagicNumber) continue;
      double pnl = PositionGetDouble(POSITION_PROFIT);
      long type = PositionGetInteger(POSITION_TYPE);
      bool opposite = (type == POSITION_TYPE_BUY && currentDirection < 0) ||
                      (type == POSITION_TYPE_SELL && currentDirection > 0);
      if(pnl >= TargetProfitUSD || opposite)
      {
         if(!trade.PositionClose(ticket))
            Print("Close failed ticket=", ticket, " retcode=", trade.ResultRetcode());
      }
   }
}

double FloorVolume(double value, double step)
{
   if(step <= 0) return 0;
   return MathFloor(value / step + 1e-9) * step;
}

bool BuildOrder(int direction, double atr, double &volume, double &sl, double &tp)
{
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol, tick)) return false;
   double entry = direction > 0 ? tick.ask : tick.bid;
   double distance = atr * AtrStopMultiplier;
   if(distance <= 0) return false;
   sl = direction > 0 ? entry - distance : entry + distance;
   int digits = (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS);
   sl = NormalizeDouble(sl, digits);

   double oneLotLoss = 0;
   ENUM_ORDER_TYPE orderType = direction > 0 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   if(!OrderCalcProfit(orderType, _Symbol, 1.0, entry, sl, oneLotLoss))
      return false;
   double lossPerLot = MathAbs(oneLotLoss) + EstimatedRoundTripCommissionPerLot;
   if(lossPerLot <= 0) return false;

   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double minVol = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maxVol = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   double balance = AccountInfoDouble(ACCOUNT_BALANCE);
   double riskBudget = MathMin(balance * RiskPercentPerTrade / 100.0, MaxRiskPerTradeUSD);
   if(riskBudget <= 0) return false;
   volume = FloorVolume(MathMin(riskBudget / lossPerLot, maxVol), step);
   if(volume < minVol || volume <= 0) return false;
   double estimatedLoss = lossPerLot * volume;
   if(estimatedLoss > riskBudget + 0.000001) return false;

   double oneUnitProfit = 0;
   double targetPrice = direction > 0 ? entry + 1.0 : entry - 1.0;
   if(!OrderCalcProfit(orderType, _Symbol, 1.0, entry, targetPrice, oneUnitProfit))
      return false;
   if(oneUnitProfit <= 0) return false;
   double targetDistance = (TargetProfitUSD + EstimatedRoundTripCommissionPerLot * volume) /
                           (oneUnitProfit * volume);
   tp = direction > 0 ? entry + targetDistance : entry - targetDistance;
   tp = NormalizeDouble(tp, digits);

   long stopsLevel = SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL);
   double minDistance = stopsLevel * _Point;
   if(MathAbs(entry-sl) < minDistance || MathAbs(tp-entry) < minDistance)
      return false;
   return true;
}


bool BridgeRequest(const string method, const string path, const string body, string &response)
{
   if(StringLen(BridgeSharedSecret) < 24 || StringLen(BridgeBaseUrl) < 12)
      return false;
   string url = BridgeBaseUrl + path;
   string headers = "X-Bridge-Key: " + BridgeSharedSecret + "\r\n";
   char data[], result[];
   string resultHeaders = "";
   int timeout = 900;
   int bytes = 0;
   ResetLastError();
   if(method == "POST")
   {
      headers += "Content-Type: application/json\r\n";
      StringToCharArray(body, data, 0, WHOLE_ARRAY, CP_UTF8);
      if(ArraySize(data) > 0) ArrayResize(data, ArraySize(data)-1);
      bytes = WebRequest(method, url, headers, timeout, data, result, resultHeaders);
   }
   else
   {
      bytes = WebRequest(method, url, headers, timeout, data, result, resultHeaders);
   }
   if(bytes < 200 || bytes >= 300)
   {
      lastStatus = "BRIDGE_HTTP_" + IntegerToString(bytes) +
                   "_ERR_" + IntegerToString(GetLastError());
      return false;
   }
   response = CharArrayToString(result, 0, -1, CP_UTF8);
   return true;
}

void PollBridgeCommand()
{
   if(StringLen(BridgeSharedSecret) < 24) return;
   if(lastBridgePoll > 0 && (TimeLocal()-lastBridgePoll) < 3) return;
   lastBridgePoll = TimeLocal();
   string response = "";
   if(!BridgeRequest("GET", "/api/mt5/command", "", response)) return;
   if(StringFind(response, "\\"state\\":\\"STOP\\"") >= 0)
   {
      tradingArmed = false;
      lastStatus = "TELEGRAM_STOP_RECEIVED";
   }
   else if(StringFind(response, "\\"state\\":\\"START\\"") >= 0)
   {
      if(IsExpectedDemo())
      {
         tradingArmed = true;
         lastStatus = "TELEGRAM_START_RECEIVED_DEMO";
      }
      else
      {
         tradingArmed = false;
         lastStatus = "TELEGRAM_START_BLOCKED_NOT_DEMO";
      }
   }
}

void SendBridgeStatus()
{
   if(StringLen(BridgeSharedSecret) < 24) return;
   if(lastBridgeStatus > 0 && (TimeLocal()-lastBridgeStatus) < 5) return;
   lastBridgeStatus = TimeLocal();
   string mode = "UNKNOWN";
   long accountMode = AccountInfoInteger(ACCOUNT_TRADE_MODE);
   if(accountMode == ACCOUNT_TRADE_MODE_DEMO) mode = "DEMO";
   else if(accountMode == ACCOUNT_TRADE_MODE_REAL) mode = "REAL";
   else if(accountMode == ACCOUNT_TRADE_MODE_CONTEST) mode = "CONTEST";
   string payload = "{";
   payload += "\\"server\\":\\"" + AccountInfoString(ACCOUNT_SERVER) + "\\",";
   payload += "\\"account_mode\\":\\"" + mode + "\\",";
   payload += "\\"balance\\":" + DoubleToString(AccountInfoDouble(ACCOUNT_BALANCE), 2) + ",";
   payload += "\\"equity\\":" + DoubleToString(AccountInfoDouble(ACCOUNT_EQUITY), 2) + ",";
   payload += "\\"positions\\":" + IntegerToString(CountOurPositions()) + ",";
   payload += "\\"trading_armed\\":" + (tradingArmed ? "true" : "false") + ",";
   payload += "\\"last_status\\":\\"" + lastStatus + "\\",";
   payload += "\\"binance_price\\":" + DoubleToString(binanceSpotPrice, 2) + ",";
   payload += "\\"binance_age\\":" + IntegerToString(lastSpotUpdate > 0 ? (int)(TimeLocal()-lastSpotUpdate) : 999999) + ",";
   payload += "\\"signal\\":\\"" + (cachedDirection > 0 ? "BUY" : (cachedDirection < 0 ? "SELL" : "WAIT")) + "\\",";
   payload += "\\"symbol\\":\\"" + _Symbol + "\\"";
   payload += "}";
   string response = "";
   BridgeRequest("POST", "/api/mt5/status", payload, response);
}

void ProcessMarketCycle()
{
   if(_Symbol != "BTCUSD")
   {
      lastStatus = "ATTACH_TO_BTCUSD_CHART";
      UpdateStatusPanel();
      return;
   }
   if(!IsExpectedDemo())
   {
      lastStatus = "BLOCKED_NOT_EXPECTED_XM_DEMO";
      UpdateStatusPanel();
      return;
   }

   datetime nowLocal = TimeLocal();
   if(lastSpotPoll == 0 || (nowLocal-lastSpotPoll) >= PollIntervalSeconds)
   {
      lastSpotPoll = nowLocal;
      double freshSpot = 0.0;
      if(FetchBinanceSpot(freshSpot))
      {
         binanceSpotPrice = freshSpot;
         lastSpotUpdate = TimeLocal();
      }
   }

   bool newClosedM1 = false;
   datetime t1 = 0, t5 = 0;
   if(lastCandleRefresh == 0 ||
      (TimeLocal()-lastCandleRefresh) >= CandleRefreshSeconds)
   {
      lastCandleRefresh = TimeLocal();
      if(FetchBinanceCandles("1m", m1Closes, m1Highs, m1Lows, t1) &&
         FetchBinanceCandles("5m", m5Closes, m5Highs, m5Lows, t5))
      {
         cachedDirection = 0;
         int d1 = Direction(m1Closes);
         int d5 = Direction(m5Closes);
         // Prefer full M1/M5 agreement. If they disagree or M5 is neutral,
         // fall back to the latest closed Binance M1 candle direction.
         if(d1 != 0 && d1 == d5)
            cachedDirection = d1;
         else
         {
            int n1 = ArraySize(m1Closes);
            if(n1 >= 2)
            {
               double lastMove = m1Closes[n1-1] - m1Closes[n1-2];
               if(lastMove > 0) cachedDirection = 1;
               else if(lastMove < 0) cachedDirection = -1;
            }
         }
         cachedAtr = CalcATR(m1Highs, m1Lows, m1Closes, AtrPeriod);
         if(t1 > 0 && t1 != lastProcessedM1Open)
         {
            newClosedM1 = true;
            lastProcessedM1Open = t1;
         }
      }
   }

   if(tradingArmed)
      ManagePositions(cachedDirection);

   if(!tradingArmed)
   {
      lastStatus = "SAFE_MODE_ANALYSIS_ONLY";
      UpdateStatusPanel();
      return;
   }

   int spotAge = (lastSpotUpdate > 0 ? (int)(TimeLocal()-lastSpotUpdate) : 999999);
   if(binanceSpotPrice <= 0 || spotAge > SpotStaleSeconds)
   {
      lastStatus = "BLOCKED_STALE_BINANCE_SPOT";
      UpdateStatusPanel();
      return;
   }
   if(!newClosedM1)
   {
      UpdateStatusPanel();
      return;
   }

   if(cachedDirection == 0)
   {
      lastStatus = "NO_DIRECTION_FROM_CLOSED_M1";
      UpdateStatusPanel();
      return;
   }

   MqlTick tick;
   if(!SymbolInfoTick(_Symbol, tick)) return;
   double mid = (tick.ask + tick.bid) / 2.0;
   double basis = MathAbs(binanceSpotPrice-mid) / mid * 100.0;
   if(basis > MaxBinanceXmBasisPercent)
   {
      lastStatus = "BLOCKED_BINANCE_XM_BASIS";
      UpdateStatusPanel();
      return;
   }
   double spreadPoints = (tick.ask-tick.bid)/_Point;
   if(spreadPoints > MaxSpreadPoints)
   {
      lastStatus = "BLOCKED_SPREAD";
      UpdateStatusPanel();
      return;
   }
   if(CountOurPositions() >= PositionCap(AccountInfoDouble(ACCOUNT_BALANCE)))
   {
      lastStatus = "POSITION_LIMIT_REACHED";
      UpdateStatusPanel();
      return;
   }

   double volume = 0, sl = 0, tp = 0;
   if(!BuildOrder(cachedDirection, cachedAtr, volume, sl, tp))
   {
      lastStatus = "BLOCKED_RISK_OR_BROKER_MINIMUM_LOT";
      UpdateStatusPanel();
      return;
   }

   trade.SetExpertMagicNumber(MagicNumber);
   trade.SetDeviationInPoints(SlippagePoints);
   bool sent = cachedDirection > 0 ?
      trade.Buy(volume, _Symbol, 0.0, sl, tp, "BTC Binance M1/M5 BUY") :
      trade.Sell(volume, _Symbol, 0.0, sl, tp, "BTC Binance M1/M5 SELL");
   if(!sent)
   {
      lastStatus = "ORDER_REJECTED_" + IntegerToString((int)trade.ResultRetcode());
      Print(lastStatus, " ", trade.ResultRetcodeDescription());
      UpdateStatusPanel();
      return;
   }
   lastStatus = cachedDirection > 0 ? "DEMO_BUY_OPENED" : "DEMO_SELL_OPENED";
   UpdateStatusPanel();
}

void OnTick()
{
   // Market processing is timer-driven so Binance polling is independent of XM tick frequency.
}

void OnTimer()
{
   ProcessMarketCycle();
}

int OnInit()
{
   trade.SetExpertMagicNumber(MagicNumber);
   tradingArmed = EnableDemoTrading;
   EventSetTimer((int)MathMax(1, PollIntervalSeconds));
   CreateControlButton(startButton, "START", 10, clrDarkGreen);
   CreateControlButton(stopButton, "STOP", 112, clrFireBrick);
   if(!IsExpectedDemo())
   {
      Print("BLOCKED: attach only to XMGlobal-MT5 2 DEMO. Current server=",
            AccountInfoString(ACCOUNT_SERVER), " mode=",
            AccountInfoInteger(ACCOUNT_TRADE_MODE));
      lastStatus = "BLOCKED_NOT_EXPECTED_XM_DEMO";
   }
   else
      lastStatus = "CONNECTED_XM_DEMO_SAFE_MODE";
   Print("BTC AI Trader EA initialized. Initial tradingArmed=", tradingArmed,
         ". Binance REST spot polling: 1 second. Add https://api.binance.com to MT5 WebRequest allowlist.");
   UpdateStatusPanel();
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   ObjectDelete(0, startButton);
   ObjectDelete(0, stopButton);
   Comment("");
   Print("BTC AI Trader EA stopped. Last status=", lastStatus);
}

void OnChartEvent(const int id, const long &lparam, const double &dparam, const string &sparam)
{
   if(id != CHARTEVENT_OBJECT_CLICK) return;
   if(sparam == startButton)
   {
      ObjectSetInteger(0, startButton, OBJPROP_STATE, false);
      if(!IsExpectedDemo())
      {
         tradingArmed = false;
         lastStatus = "START_BLOCKED_NOT_XM_DEMO";
      }
      else
      {
         tradingArmed = true;
         lastStatus = "DEMO_ENTRIES_STARTED";
      }
      UpdateStatusPanel();
   }
   else if(sparam == stopButton)
   {
      ObjectSetInteger(0, stopButton, OBJPROP_STATE, false);
      tradingArmed = false;
      lastStatus = "NEW_ENTRIES_STOPPED";
      UpdateStatusPanel();
   }
}
